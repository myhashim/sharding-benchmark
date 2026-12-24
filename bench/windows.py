"""Build the 12 workload windows and their METIS placements from the public AWS Ethereum archive.

Example: python3 bench/windows.py --era 2016 --out windows
Each window folder holds replay.csv (transfers for the emulator), placement_K.csv (METIS on the earlier
transfers, for K shards), brokers.txt and window.json. The transfers are checked against windows.sha256.
"""
import argparse, hashlib, json, os, sys
import numpy as np, pandas as pd, pymetis

SOURCE = "aws-public-blockchain/v1.0/eth/transactions/"
ERAS = {  # name: (day of the first block, first block, last block allowed)
    "2016": ("2016-08-02",  2_000_000,  2_283_415),   # stops before the denial-of-service attacks
    "2020": ("2020-05-04", 10_000_000, 10_999_999),
    "2024": ("2024-06-01", 20_000_000, 20_249_999)}
WINDOWS, HISTORY, REPLAY, SHARDS, SEED, BROKERS = 4, 150_000, 200_000, (4, 8, 16), 1, 10
NEEDED = WINDOWS * (HISTORY + REPLAY)
COLS = ["block_number", "transaction_index", "block_timestamp", "hash", "from_address", "to_address", "value",
        "receipt_gas_used", "receipt_status"]

def extract(era):
    """Successful transfers that used exactly 21,000 gas, in chain order."""
    import pyarrow.dataset as ds, pyarrow.fs as pafs
    s3 = pafs.S3FileSystem(anonymous=True, region="us-east-2")
    day, first, last = ERAS[era]
    parts, n, expect = [], 0, first
    for d in pd.date_range(day, periods=120):
        f = ds.dataset(f"{SOURCE}date={d:%Y-%m-%d}/", filesystem=s3, format="parquet")
        t = f.to_table(columns=COLS, filter=(ds.field("block_number") >= first) & (ds.field("block_number") <= last)).to_pandas()
        if t.empty: break
        t = t.sort_values(["block_number", "transaction_index"], kind="stable")
        if t.block_number.iloc[0] - expect > 50: raise ValueError(f"blocks are missing before {t.block_number.iloc[0]:,}")
        expect = int(t.block_number.iloc[-1]) + 1
        create = t.to_address.isna() | t.to_address.isin(["", "None"])
        k = t[(t.receipt_status == 1) & ~create & (t.receipt_gas_used == 21000)]
        parts.append(k); n += len(k)
        print(f"{era} {d:%Y-%m-%d} {n:,} transfers", flush=True)
        if n >= NEEDED: break
    d = pd.concat(parts, ignore_index=True).iloc[:NEEDED]
    if len(d) < NEEDED: raise ValueError("not enough transfers")
    return pd.DataFrame(dict(block=d.block_number, hash=d.hash, sender=d.from_address.str.lower(),
                             receiver=d.to_address.str.lower(), value=d.value))

def metis(s, r, n, k):
    """Partition n accounts. Edge weight is the number of transfers, account weight is its number of transfers."""
    m = s != r
    e, w = np.unique(np.stack([np.minimum(s[m], r[m]), np.maximum(s[m], r[m])], 1), axis=0, return_counts=True)
    src, dst, ww = np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]], np.r_[w, w]
    o = np.argsort(src, kind="stable"); src, dst, ww = src[o], dst[o], ww[o]
    xadj = np.r_[0, np.cumsum(np.bincount(src, minlength=n))]
    vw = np.maximum(np.bincount(np.r_[s, r], minlength=n), 1)
    _, part = pymetis.part_graph(k, xadj=xadj.tolist(), adjncy=dst.tolist(), vweights=vw.tolist(), eweights=ww.tolist(),
                                 options=pymetis.Options(seed=SEED))
    return np.array(part, dtype=np.int64)

def default_shard(names, k):
    """The emulator's own rule for accounts without a placement: the last 8 hex digits modulo k."""
    return np.array([int(a[-8:], 16) % k for a in names], dtype=np.int64)

def build(d, out, history=HISTORY):
    os.makedirs(out)
    h, r = d.iloc[:history], d.iloc[history:]
    replay = r[r.sender != r.receiver]                     # the emulator does not accept transfers to oneself
    with open(f"{out}/replay.csv", "w") as f:
        for a, b, v in zip(replay.sender, replay.receiver, replay.value):
            f.write(f",,,{a},{b},,0,0,{int(v)},,,,,,,,,\n")
    codes, names = pd.factorize(np.r_[h.sender.values, h.receiver.values, replay.sender.values, replay.receiver.values])
    H, R = codes[:2*len(h)].reshape(2, -1), codes[2*len(h):].reshape(2, -1)
    known = int(H.max()) + 1                               # history accounts are numbered first
    info = dict(first_block=int(d.block.iloc[0]), last_block=int(d.block.iloc[-1]), history=len(h), replay=len(replay),
                self_transfers_left_out=len(r) - len(replay), accounts=len(names), history_accounts=known,
                hash_list_sha256=hashlib.sha256("\n".join(d["hash"]).encode()).hexdigest(), cross_shard={}, load_max_to_mean={})
    # the broker accounts are the busiest accounts of the history, chosen in the same way for every window
    uses = np.bincount(H.ravel(), minlength=known); top = np.argsort(-uses, kind="stable")[:BROKERS]
    open(f"{out}/brokers.txt", "w").write("".join(names[i][2:] + "\n" for i in top))
    is_broker = np.zeros(len(names), bool); is_broker[top] = True
    info["replay_with_broker_account"] = round(float((is_broker[R[0]] | is_broker[R[1]]).mean()), 4)
    for k in SHARDS:
        base = default_shard(names, k); placed = base.copy(); placed[:known] = metis(H[0], H[1], known, k)
        pd.DataFrame(dict(a=[x[2:] for x in names[:known]], s=placed[:known])).to_csv(f"{out}/placement_{k}.csv", header=False, index=False)
        for name, p in (("hash", base), ("metis", placed)):
            a, b = p[R[0]], p[R[1]]
            load = np.bincount(a, minlength=k) + np.bincount(b[a != b], minlength=k)
            info["cross_shard"][f"{name}_{k}"] = round(float((a != b).mean()), 4)
            info["load_max_to_mean"][f"{name}_{k}"] = round(float(load.max() / load.mean()), 3)
    json.dump(info, open(f"{out}/window.json", "w"), indent=1)
    return info

if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("--era", choices=ERAS, required=True); p.add_argument("--out", required=True)
    a = p.parse_args()
    expected = dict(reversed(l.split()) for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "windows.sha256")) if l.strip())
    data, wrong, size = extract(a.era), [], HISTORY + REPLAY
    for w in range(WINDOWS):
        name = f"{a.era}_{w+1}"
        info = build(data.iloc[w*size:(w+1)*size], f"{a.out}/{name}")
        same = info["hash_list_sha256"] == expected.get(name)
        if not same: wrong.append(name)
        print(name, "matches" if same else "DOES NOT MATCH", json.dumps(info), flush=True)
    if wrong: sys.exit(f"These windows differ from the recorded ones: {wrong}")
