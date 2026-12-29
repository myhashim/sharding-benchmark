"""Measure account reuse and the cross-shard share of each window without running the emulator.

Example: python3 bench/workload.py --era 2016 --out workload_2016.csv
It uses the placement rules of windows.py. Transfers to oneself are not replayed, so they are left out of the replay.
The row "long" replays the last 200,000 transfers of the era after a history of 1,200,000 transfers.
"""
import argparse, csv, os, sys
import numpy as np, pandas as pd
import windows as w

def measure(d, history, name, shards):
    h, r = d.iloc[:history], d.iloc[history:]; r = r[r.sender != r.receiver]
    c, names = pd.factorize(np.r_[h.sender.values, h.receiver.values, r.sender.values, r.receiver.values])   # same order as windows.py
    n, known = len(names), int(c[:2*history].max()) + 1; hs, hr = c[:2*history].reshape(2, -1); rs, rr = c[2*history:].reshape(2, -1)
    act = np.unique(c[2*history:]); aid = np.searchsorted(act, np.arange(n))      # accounts of the replay, numbered from 0
    top = d.receiver.value_counts().iloc[:10].sum() / len(d); accounts = pd.concat([d.sender, d.receiver]).nunique()
    base = dict(window=name, history=history, replay=len(rs), accounts=accounts, uses=round(2 * len(d) / accounts, 3),
                known_both=round(float(((rs < known) & (rr < known)).mean()), 4), top10=round(float(top), 4))
    for k in shards:
        base_shard = w.default_shard(names, k); past = base_shard.copy(); best = base_shard.copy()
        past[:known] = w.metis(hs, hr, known, k); best[act] = w.metis(aid[rs], aid[rr], len(act), k)
        for p, x in (("hash", base_shard), ("history", past), ("perfect", best)):
            a, b = x[rs], x[rr]; load = np.bincount(a, minlength=k) + np.bincount(b[a != b], minlength=k)
            yield dict(base, shards=k, placement=p, cross_shard=round(float((a != b).mean()), 4), max_to_mean=round(float(load.max() / load.mean()), 4))

if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("--era", choices=w.ERAS, required=True); p.add_argument("--out", required=True); a = p.parse_args()
    d, size, out = w.extract(a.era), w.HISTORY + w.REPLAY, []
    for i in range(w.WINDOWS): out += measure(d.iloc[i*size:(i+1)*size], w.HISTORY, f"{a.era}_{i+1}", w.SHARDS)
    out += measure(d, len(d) - w.REPLAY, f"{a.era}_long", (8,))
    with open(a.out, "w", newline="") as f:
        x = csv.DictWriter(f, out[0], lineterminator="\n"); x.writeheader(); x.writerows(out)
