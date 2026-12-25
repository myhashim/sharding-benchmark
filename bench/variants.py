"""Make a changed copy of a workload window for each starting placement. Only the receivers change.

ratio50, ratio80   The cross-shard ratio under the starting placement becomes 0.5 or 0.8. Pairs of transfers swap their
                   receivers, so every account sends and receives as often as before. Swaps stay within 5,000 transfers.
hot25, hot5        30% of the transfers go to 20 accounts of one shard. This hotspot moves to another shard every 25 or 5
                   seconds (at the given sending rate). The accounts come from the history and are not brokers.

Usage: variants.py WINDOW_FOLDER VARIANT SHARDS RATE    writes WINDOW_FOLDER-VARIANT-hash and WINDOW_FOLDER-VARIANT-metis
"""
import json, os, random, shutil, sys

BLOCK, HOT_ACCOUNTS, HOT_SHARE = 5000, 20, 0.3

def cross(s, r, shard, lo, hi):
    return [i for i in range(lo, hi) if shard[s[i]] != shard[r[i]]]

def set_ratio(s, r, shard, k, lo, hi, target, rng):
    """Swap receivers inside [lo, hi) until the share of cross-shard transfers is as close to the target as possible."""
    c = cross(s, r, shard, lo, hi); need = round(target * (hi - lo)); now = len(c)
    if now < need:                                     # two transfers inside different shards both become cross-shard
        inside = [i for i in range(lo, hi) if shard[s[i]] == shard[r[i]]]; rng.shuffle(inside)
        by = [[] for _ in range(k)]
        for i in inside: by[shard[s[i]]].append(i)
        while need - now >= 2:
            x, y = sorted(range(k), key=lambda q: -len(by[q]))[:2]
            if not by[y]: break
            i, j = by[x].pop(), by[y].pop(); r[i], r[j] = r[j], r[i]; now += 2
        return
    rng.shuffle(c)
    out, into = [set() for _ in range(k)], [set() for _ in range(k)]       # cross-shard transfers by sender and receiver shard
    for i in c: out[shard[s[i]]].add(i); into[shard[r[i]]].add(i)
    skip = set()
    for i in c:
        if now <= need: break
        x = shard[s[i]]
        if i not in out[x]: continue                   # it is no longer cross-shard
        j = next((j for j in into[x] if s[i] != r[j] and s[j] != r[i]), None)
        if j is None: continue
        y, z = shard[s[j]], shard[r[i]]
        out[x].discard(i); into[z].discard(i); into[x].discard(j)
        r[i], r[j] = r[j], r[i]; now -= 1
        if y == z: out[y].discard(j); now -= 1
        else: into[z].add(j)

def add_hotspot(s, r, shard, k, period, accounts, rng):
    by = [[] for _ in range(k)]
    for a in accounts: by[shard[a]].append(a)
    x = None
    for lo in range(0, len(s), period):
        x = rng.choice([q for q in range(k) if q != x]); hot = rng.sample(by[x], HOT_ACCOUNTS)
        for i in range(lo, min(lo + period, len(s))):
            if rng.random() < HOT_SHARE: r[i] = rng.choice([a for a in hot if a != s[i]])

def make(window, variant, k, rate, placement):
    out = f"{window}-{variant}-{placement}"; os.makedirs(out)
    rows = [l.rstrip("\n").split(",") for l in open(f"{window}/replay.csv")]
    s, r = [x[3] for x in rows], [x[4] for x in rows]
    placed = dict(l.strip().split(",") for l in open(f"{window}/placement_{k}.csv"))
    history = list(placed)
    shard = {a: int(placed[a[2:]]) if placement == "metis" and a[2:] in placed else int(a[-8:], 16) % k
             for a in set(s) | set(r) | {"0x" + a for a in history}}
    brokers = {"0x" + l.strip() for l in open(f"{window}/brokers.txt")}
    before = r[:]; rng = random.Random(1); n = len(s)
    if variant.startswith("ratio"):
        target = int(variant[5:]) / 100
        for lo in range(0, n, BLOCK): set_ratio(s, r, shard, k, lo, min(lo + BLOCK, n), target, rng)
        set_ratio(s, r, shard, k, 0, n, target, rng)   # corrects the blocks that could not reach the target
        assert sorted(before) == sorted(r)
    else:
        add_hotspot(s, r, shard, k, int(variant[3:]) * rate, ["0x" + a for a in history if "0x" + a not in brokers], rng)
    assert all(a != b for a, b in zip(s, r))
    with open(f"{out}/replay.csv", "w") as f:
        for x, b in zip(rows, r): x[4] = b; f.write(",".join(x) + "\n")
    shutil.copy(f"{window}/brokers.txt", out); shutil.copy(f"{window}/placement_{k}.csv", out)
    load = [0] * k
    for a, b in zip(s, r):
        load[shard[a]] += 1
        if shard[a] != shard[b]: load[shard[b]] += 1
    info = dict(window=os.path.basename(out), transfers=n, receivers_changed=round(sum(a != b for a, b in zip(before, r)) / n, 4),
                cross_shard=round(len(cross(s, r, shard, 0, n)) / n, 4), load_max_to_mean=round(max(load) * k / sum(load), 3),
                with_broker=round(sum(a in brokers or b in brokers for a, b in zip(s, r)) / n, 4))
    json.dump(info, open(f"{out}/window.json", "w"), indent=1); print(json.dumps(info))

if __name__ == "__main__":
    window, variant, k, rate = sys.argv[1].rstrip("/"), sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    for p in ("hash", "metis"): make(window, variant, k, rate, p)
