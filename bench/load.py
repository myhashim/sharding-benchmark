"""Count the block entries that each design puts on every shard. No emulation is needed.

Example: python3 bench/load.py --era 2016 --out load_2016.csv
A transfer inside one shard needs one block entry and a cross-shard transfer needs one entry in each of two shards.
With brokers, a transfer that involves a broker needs one entry in the shard of the other account (as in the emulator).
max_to_mean is the load of the busiest shard divided by the average load. The two migration designs are left out,
because their placement changes during a run.
"""
import argparse, csv, os, sys, tempfile
import numpy as np, pandas as pd
import variants, windows

def entries(s, r, shard, k, brokers):
    """Block entries of each shard, and the share of transfers that need two shards."""
    a, b = shard[s], shard[r]; bs, br = brokers[s], brokers[r]
    one = bs | br; two = ~one & (a != b); inside = ~one & (a == b)
    # a transfer from a broker runs in the shard of the receiver, a transfer to a broker in the shard of the sender
    n = np.bincount(np.where(bs, b, a)[one], minlength=k) + np.bincount(a[inside], minlength=k)
    return n + np.bincount(a[two], minlength=k) + np.bincount(b[two], minlength=k), float(two.mean())

def rows(folder, name, variant, k, order, counts, placements):
    t = pd.read_csv(f"{folder}/replay.csv", header=None, usecols=[3, 4], dtype=str)
    history = pd.read_csv(f"{folder}/placement_{k}.csv", header=None, dtype={0: str, 1: int})
    codes, names = pd.factorize(np.r_[t[3].values, t[4].values]); s, r = codes.reshape(2, -1)
    base = windows.default_shard(names, k)
    metis = pd.Series(names).str[2:].map(dict(zip(history[0], history[1]))).fillna(pd.Series(base)).astype(int).values
    for p in placements:
        for c in counts:
            n, cross = entries(s, r, base if p == "hash" else metis, k, np.isin(names, order[:c]))
            yield dict(window=name, variant=variant, shards=k, placement=p, brokers=c, transfers=len(s), cross_shard=round(cross, 4),
                       max_to_mean=round(float(n.max() / n.mean()), 4), min_to_mean=round(float(n.min() / n.mean()), 4),
                       entries=" ".join(map(str, n)))

if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("--era", choices=windows.ERAS, required=True); p.add_argument("--out", required=True)
    a = p.parse_args(); here = os.path.dirname(os.path.abspath(__file__))
    expected = dict(reversed(l.split()) for l in open(f"{here}/windows.sha256") if l.strip())
    data, size, out = windows.extract(a.era), windows.HISTORY + windows.REPLAY, []
    with tempfile.TemporaryDirectory() as tmp:
        for w in range(windows.WINDOWS):
            name, d = f"{a.era}_{w+1}", data.iloc[w*size:(w+1)*size]; f = f"{tmp}/{name}"
            if windows.build(d, f)["hash_list_sha256"] != expected.get(name): sys.exit(f"{name} differs from the recorded window")
            h = d.iloc[:windows.HISTORY]
            c, names = pd.factorize(np.r_[h.sender.values, h.receiver.values])
            order = names[np.argsort(-np.bincount(c), kind="stable")[:80]]      # the busiest accounts, as in windows.py
            assert [x[2:] for x in order[:10]] == open(f"{f}/brokers.txt").read().split()
            for k in windows.SHARDS: out += rows(f, name, "none", k, order, (0, 10, 20, 40, 80) if k == 8 else (0, 10), ("hash", "metis"))
            for v in ("ratio50", "ratio80"):
                for q in ("hash", "metis"):
                    variants.make(f, v, 8, 4000, q); out += rows(f"{f}-{v}-{q}", name, v, 8, order, (0, 10), (q,))
    with open(a.out, "w", newline="") as f:
        x = csv.DictWriter(f, out[0], lineterminator="\n"); x.writeheader(); x.writerows(out)
