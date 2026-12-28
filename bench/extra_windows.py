"""Build the workload windows of the three additional tests from the public AWS Ethereum archive.

Example: python3 bench/extra_windows.py --test tokens --era 2024 --out windows
  migration  plain transfers, 150,000 history and 400,000 replay. The 2016 era starts earlier, at the latest
             multiple of 50,000 blocks that leaves enough transfers before the denial-of-service attacks.
  brokers    the 12 windows of the main comparison, with lists of the 20, 40 and 80 busiest accounts of the history.
  tokens     plain transfers and direct calls of transfer(address,uint256), in chain order. The receiver is read from
             the call. The token contract is not an account of the workload, because every shard is assumed to keep
             the token balances of its own accounts.
A report with the share of transactions covered and the expected cross-shard shares is written to OUT/report.json.
"""
import argparse, json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import windows as w

LONG_REPLAY, BROKER_NUMBERS, SELECTOR = 400_000, (10, 20, 40, 80), "0xa9059cbb"
EARLY_2016 = ("2016-06-10", 1_700_000, 2_283_415)

def choose(t):
    """Keep plain transfers and direct token transfers. t holds one day, with the first 74 characters of the input."""
    ok = (t.receipt_status == 1) & ~(t.to_address.isna() | t.to_address.isin(["", "None"]))
    plain = ok & (t.receipt_gas_used == 21000)
    token = ok & ~plain & t["head"].str.startswith(SELECTOR, na=False) & (t.input_length >= 138)
    k = t[plain | token].copy(); k["token"] = token[k.index]
    k["contract"] = k.to_address.str.lower().where(k.token, "")
    # the 32-byte address argument starts at character 10, and its last 20 bytes are the address
    k["receiver"] = ("0x" + k["head"].str[34:74].str.lower()).where(k.token, k.to_address.str.lower())
    k["value"] = k["value"].where(~k.token, 1)     # amounts of different tokens cannot be compared, so 1 is used
    return pd.DataFrame(dict(block=k.block_number, hash=k.hash, sender=k.from_address.str.lower(), receiver=k.receiver,
                             value=k.value, token=k.token, contract=k.contract))

def days(day, first, last):
    """Yield the transactions of each day from the first block on, in chain order."""
    import pyarrow.compute as pc, pyarrow.dataset as ds, pyarrow.fs as pafs
    s3 = pafs.S3FileSystem(anonymous=True, region="us-east-2")
    cols = {c: ds.field(c) for c in w.COLS}
    cols.update(head=pc.utf8_slice_codeunits(ds.field("input"), 0, 74), input_length=pc.utf8_length(ds.field("input")))
    expect = None
    for d in pd.date_range(day, periods=120):
        f = ds.dataset(f"{w.SOURCE}date={d:%Y-%m-%d}/", filesystem=s3, format="parquet")
        t = f.to_table(columns=cols, filter=(ds.field("block_number") >= first) & (ds.field("block_number") <= last)).to_pandas()
        if t.empty:
            if expect is None: continue
            return
        t = t.sort_values(["block_number", "transaction_index"], kind="stable").reset_index(drop=True)
        if t.block_number.iloc[0] - (expect or first) > 50: raise ValueError(f"blocks are missing before {t.block_number.iloc[0]:,}")
        expect = int(t.block_number.iloc[-1]) + 1
        yield f"{d:%Y-%m-%d}", t

def collect(source, need, tokens):
    """Join the days until there are enough transfers. Also count all transactions of each block."""
    parts, blocks, n = [], [], 0
    for day, t in source:
        k = choose(t)
        blocks.append(t.groupby("block_number").size())
        if not tokens: k = k[~k.token]
        parts.append(k); n += len(k)
        print(f"{day} {len(t):,} transactions, {n:,} transfers kept, {k.token.mean():.1%} of them tokens", flush=True)
        if need and n >= need: break
    d = pd.concat(parts, ignore_index=True)
    if need and len(d) < need: raise ValueError(f"only {len(d):,} transfers of {need:,}")
    return d, pd.concat(blocks).groupby(level=0).sum()

def check_tokens(d, day):
    """Share of the token transfers kept on one day that the archive's own table of token transfers confirms."""
    import pyarrow.dataset as ds, pyarrow.fs as pafs
    s3 = pafs.S3FileSystem(anonymous=True, region="us-east-2")
    f = ds.dataset(f"{w.SOURCE.replace('/transactions/', '/token_transfers/')}date={day}/", filesystem=s3, format="parquet")
    t = f.to_table(columns=["transaction_hash", "from_address", "to_address"], filter=ds.field("block_number") <= int(d.block.max())).to_pandas()
    k = d[d.token]; clean = lambda x: x.astype(str).str.lower().str.removeprefix("0x")
    key = lambda h, a, b: list(zip(clean(h), clean(a).str[-40:], clean(b).str[-40:]))     # some tables pad addresses to 32 bytes
    ours, theirs = key(k.hash, k.sender, k.receiver), set(key(t.transaction_hash, t.from_address, t.to_address))
    hashes = {x[0] for x in theirs}; found = [x in theirs for x in ours]
    print(f"{day} archive has {len(t):,} token transfers, {sum(x[0] in hashes for x in ours):,} of {len(ours):,} transactions found, "
          f"{sum(found):,} with the same sender and receiver", flush=True)
    if len(t): print("example from the archive", t.iloc[0].to_dict(), "example from the window", ours[0], flush=True)
    return sum(found) / max(len(ours), 1)

def early_start(d, need, step=50_000):
    """The latest multiple of `step` blocks with at least `need` transfers from it to the end of the data."""
    b = d.block.values
    for start in range(int(b[-1]) // step * step, int(b[0]) - 1, -step):
        i = int(np.searchsorted(b, start))
        if len(b) - i >= need: return start, d.iloc[i:].reset_index(drop=True)
    raise ValueError("the data do not reach far enough back")

def broker_lists(d, out, history):
    """Write the lists of the busiest accounts and the cross-shard share that each list leaves with 8 shards."""
    h, r = d.iloc[:history], d.iloc[history:]; r = r[r.sender != r.receiver]
    codes, names = pd.factorize(np.r_[h.sender.values, h.receiver.values, r.sender.values, r.receiver.values])
    H, R = codes[:2*len(h)], codes[2*len(h):].reshape(2, -1); known = int(H.max()) + 1
    order = np.argsort(-np.bincount(H, minlength=known), kind="stable")
    place = {"hash": w.default_shard(names, 8)}; place["metis"] = place["hash"].copy()
    p = pd.read_csv(f"{out}/placement_8.csv", header=None, names=["a", "s"], dtype={"a": str}); assert len(p) == known
    place["metis"][:known] = p.s.values
    share = {}
    for n in BROKER_NUMBERS:
        open(f"{out}/brokers_{n}.txt", "w").write("".join(names[i][2:] + "\n" for i in order[:n]))
        b = np.zeros(len(names), bool); b[order[:n]] = True; free = ~(b[R[0]] | b[R[1]])
        share[f"{n}_brokers"] = {k: round(float(((v[R[0]] != v[R[1]]) & free).mean()), 4) for k, v in place.items()}
    assert open(f"{out}/brokers_10.txt").read() == open(f"{out}/brokers.txt").read()
    return share

def make(d, per_block, out, name, history, replay):
    size, report = history + replay, []
    for i in range(w.WINDOWS):
        x = d.iloc[i*size:(i+1)*size]; f = f"{out}/{name}_{i+1}"
        info = w.build(x, f, history=history); info["window"] = os.path.basename(f)
        # The first and last block may be shared with other windows, so this share is slightly low or high by one block.
        total = int(per_block.loc[info["first_block"]:info["last_block"]].sum())
        info.update(all_transactions=total, covered=round(len(x) / total, 4), covered_plain=round(float((~x.token).sum()) / total, 4),
                    token_share=round(float(x.token.mean()), 4), token_contracts=int(x.contract[x.token].nunique()),
                    top_contract_share=round(float(x.contract[x.token].value_counts(normalize=True).max()), 4) if x.token.any() else 0,
                    after_brokers=broker_lists(x, f, history))
        json.dump(info, open(f"{f}/window.json", "w"), indent=1); report.append(info); print(json.dumps(info), flush=True)
    return report

if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("--test", choices=["migration", "brokers", "tokens"], required=True)
    p.add_argument("--era", choices=w.ERAS, required=True); p.add_argument("--out", required=True); a = p.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    replay = LONG_REPLAY if a.test == "migration" else w.REPLAY
    need, start = w.WINDOWS * (w.HISTORY + replay), w.ERAS[a.era][1]
    if a.test == "migration" and a.era == "2016":
        d, per_block = collect(days(*EARLY_2016), None, False); start, d = early_start(d, need)
    else:
        d, per_block = collect(days(*w.ERAS[a.era]), need, a.test == "tokens")
    if a.test == "tokens":
        first_day = d[d.block < d.block.iloc[0] + 1000]     # the first 1,000 blocks lie within the first two days
        found = [check_tokens(first_day, f"{x:%Y-%m-%d}") for x in pd.date_range(w.ERAS[a.era][0], periods=2)]
        print(f"token transfers of the first 1,000 blocks confirmed by the archive: {sum(found):.2%}", flush=True)
    print(f"{a.era} starts at block {start:,}", flush=True)
    name = a.era if a.test == "brokers" else f"{a.era}{a.test[0]}"      # 2016m_1 for migration, 2016t_1 for tokens
    report = make(d, per_block, a.out, name, w.HISTORY, replay)
    json.dump(report, open(f"{a.out}/report.json", "w"), indent=1)
    # every window must be the same as the recorded one, where one is recorded
    known, wrong = {}, []
    for f in ("windows.sha256", "extra_windows.sha256"):
        if os.path.exists(f"{here}/{f}"): known.update(reversed(l.split()) for l in open(f"{here}/{f}") if l.strip())
    for r in report:
        same = known.get(r["window"]); state = "not recorded yet" if same is None else "matches" if same == r["hash_list_sha256"] else "DOES NOT MATCH"
        print(r["hash_list_sha256"], "", r["window"], state)
        if state == "DOES NOT MATCH" or (a.test == "brokers" and same is None): wrong.append(r["window"])
    if wrong: sys.exit(f"These windows differ from the recorded ones: {wrong}")
