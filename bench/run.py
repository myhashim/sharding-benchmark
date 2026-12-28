"""Run one BlockEmulator experiment on this machine and save a one-line summary.

Example: python3 bench/run.py --binary ./emulator --method Relay --shards 8 --nodes 8 --out results/a
"""
import argparse, csv, glob, json, os, platform, shutil, subprocess, sys, time

METHODS = {"CLPA_Broker": 0, "CLPA": 1, "Broker": 2, "Relay": 3}
a = argparse.ArgumentParser()
a.add_argument("--binary", required=True); a.add_argument("--method", choices=METHODS, required=True)
a.add_argument("--shards", type=int, required=True); a.add_argument("--nodes", type=int, required=True)
a.add_argument("--window", help="folder made by windows.py, with replay.csv and the METIS placements")
a.add_argument("--placement", choices=["metis", "hash"], help="placement at the start, METIS if a window is given")
a.add_argument("--data", default="selectedTxs_300K.csv"); a.add_argument("--txs", type=int, help="default is the whole window or 80000")
a.add_argument("--rate", type=int, default=2000); a.add_argument("--seed", type=int, default=1)
a.add_argument("--port", type=int, default=19000, help="first port. Runs at the same time need ports 5000 apart")
a.add_argument("--slow", type=int, default=1, help="stretch the emulated clock by this factor")
a.add_argument("--set", action="append", default=[], help="extra emulator setting, for example Delay=50")
a.add_argument("--brokers", type=int, help="use the list brokers_N.txt of the window, 10 accounts if not given")
a.add_argument("--limit", type=int, default=1500, help="stop after this many emulated seconds"); a.add_argument("--out", required=True)
a = a.parse_args()
if a.window: a.data = f"{a.window}/replay.csv"
a.placement = a.placement or ("metis" if a.window else "hash")
if a.placement == "metis" and not a.window: sys.exit("METIS placement needs --window")
a.txs = a.txs or (sum(1 for _ in open(a.data)) if a.window else 80000)
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
binary, data, out = map(os.path.abspath, (a.binary, a.data, a.out))
if os.path.exists(out): sys.exit(f"{out} already exists")
os.makedirs(out)

cfg = json.load(open(f"{here}/paramsConfig.json"))
cfg.update(ConsensusMethod=METHODS[a.method], TotalDataSize=a.txs, InjectSpeed=a.rate, DatasetFile=data, TxBatchSize=a.rate, PbftViewChangeTimeOut=60000, Seed=a.seed, Slowdown=a.slow, LinkBandwidth=-1,
           PlacementFile=os.path.abspath(f"{a.window}/placement_{a.shards}.csv") if a.placement == "metis" and a.shards > 1 else "")
if a.brokers: cfg["BrokerNum"] = a.brokers
for kv in a.set:
    k, v = kv.split("=")
    if k not in cfg: sys.exit(f"unknown setting {k}")
    cfg[k] = int(v)
json.dump(cfg, open(f"{out}/paramsConfig.json", "w"), indent=1)
ip = {str(s): {str(n): f"127.0.0.1:{a.port + 1000 + s*200 + n}" for n in range(a.nodes)} for s in range(a.shards)}
ip["2147483647"] = {"0": f"127.0.0.1:{a.port}"}
json.dump(ip, open(f"{out}/ipTable.json", "w"))

# the emulator reads its broker list from here
if a.window: os.makedirs(f"{out}/broker"); shutil.copy(f"{a.window}/brokers{f'_{a.brokers}' if a.brokers else ''}.txt", f"{out}/broker/broker")
else: os.symlink(f"{here}/broker", f"{out}/broker")

def cpu_times():
    v = list(map(int, open("/proc/stat").readline().split()[1:9]))
    return sum(v), v[3] + v[4], v[7]          # total, idle, stolen by other virtual machines
def mem_used():
    m = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/meminfo")}
    return (m["MemTotal"] - m["MemAvailable"]) / 1048576

size = ["-N", str(a.nodes), "-S", str(a.shards)]
log = open(f"{out}/log.txt", "w")
start = lambda extra: subprocess.Popen([binary, *extra, *size], cwd=out, stdout=log, stderr=log)
t0 = time.time()
nodes = [start(["-s", str(s), "-n", str(n)]) for s in range(a.shards) for n in range(a.nodes)]
sup = start(["-c"])
busy, stolen, mem, last, crashed = [], [], [], cpu_times(), 0
while sup.poll() is None and time.time() - t0 < a.limit * a.slow:
    time.sleep(1)
    now = cpu_times(); d = [x - y for x, y in zip(now, last)]; last = now
    busy.append(1 - d[1] / max(d[0], 1)); stolen.append(d[2] / max(d[0], 1)); mem.append(mem_used())
    crashed = max(crashed, sum(p.poll() not in (None, 0) for p in nodes))
finished = sup.poll() == 0
time.sleep(4)
crashed = max(crashed, sum(p.poll() not in (None, 0) for p in nodes))
for p in nodes + [sup]:
    if p.poll() is None: p.kill()
    p.wait()

r = dict(method=a.method, placement=a.placement, window=os.path.basename(a.window.rstrip("/")) if a.window else "sample",
         shards=a.shards, nodes=a.nodes, txs=a.txs, rate=a.rate, seed=a.seed, slow=a.slow, brokers=cfg["BrokerNum"], settings=" ".join(a.set),
         finished=finished, crashed=crashed, seconds=round(time.time() - t0), cores=os.cpu_count(),
         cpu=next((l.split(":")[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name")), platform.machine()),
         cpu_mean=round(sum(busy)/len(busy), 3), cpu_over_90=round(sum(b > .9 for b in busy)/len(busy), 3),
         stolen_mean=round(sum(stolen)/len(stolen), 4), memory_peak_gb=round(max(mem), 1))
def table(name):
    f = glob.glob(f"{out}/expTest/result/**/{name}.csv", recursive=True)
    return list(csv.DictReader(open(f[0]))) if f else []
# Times are divided by the slowdown, so they are in emulated seconds. "seconds" above is real time.
# Throughput and latency come from the record of every transaction, defined the same way for all designs.
tx = [(int(x["Tx propose timestamp"]) / a.slow, int(x["Tx finally commit timestamp"]) / a.slow) for x in table("Tx_Details")
      if x["Tx propose timestamp"] and x["Tx finally commit timestamp"]]
if tx:
    lat = sorted(c - p for p, c in tx); q = lambda p: lat[max(0, -(-len(lat) * p // 100) - 1)]
    start, commits = min(p for p, _ in tx), sorted(c for _, c in tx)
    done = (commits[-1] - start) / 1000
    # Throughput is the slope of the number of confirmed transactions over time, fitted between 10% and 90%.
    # Dividing by the time of the last confirmation instead jumps by a whole block interval when a few
    # transactions miss a block. That time is reported separately.
    n = len(commits); mid = [((commits[i] - start) / 1000, i + 1) for i in range(n // 10, 9 * n // 10)]
    mt, mi = (sum(x[j] for x in mid) / len(mid) for j in (0, 1))
    slope = sum((t - mt) * (i - mi) for t, i in mid) / sum((t - mt) ** 2 for t, _ in mid)
    r.update(confirmed=len(tx), tps=round(slope, 1), completion_s=round(done, 2), tps_to_completion=round(n/done, 1), latency_mean_s=round(sum(lat)/len(lat)/1000, 2),
             latency_p50_s=round(q(50)/1000, 3), latency_p95_s=round(q(95)/1000, 3), latency_p99_s=round(q(99)/1000, 3))
cross = table("CrossTransaction_ratio")   # one row for each migration epoch
if cross:
    r["cross_shard"] = round(sum(float(x["CTX # in this epoch"]) for x in cross) / sum(float(x["Total tx # in this epoch"]) for x in cross), 4)
    r["epochs"] = len(cross)
# A run is valid only if every validator took part in every round.
r["out_of_sequence"] = sum("equence id is not consistent" in l or "inconsistent sequence ID" in l for l in open(f"{out}/log.txt", errors="ignore"))
r["migrations"] = [int(l.split(" moves ")[1].split()[0]) for l in open(f"{out}/log.txt", errors="ignore") if " moves " in l and "Migration" in l]
for f in glob.glob(f"{out}/expTest/result/traffic/*.json"):
    s = json.load(open(f))
    if s["Shard"] == 2147483647 or s["Shard"] >= a.shards: continue
    for name, c in s["Sent"]["network"].items():
        r["messages"] = r.get("messages", 0) + c["Messages"]; r["bytes"] = r.get("bytes", 0) + c["Bytes"]
        if "iew" in name: r["view_change_messages"] = r.get("view_change_messages", 0) + c["Messages"]
if r.get("confirmed") and "messages" in r:
    r["messages_per_tx"] = round(r["messages"]/r["confirmed"], 3); r["bytes_per_tx"] = round(r["bytes"]/r["confirmed"])
json.dump(r, open(f"{out}/summary.json", "w"), indent=1)
print(json.dumps(r))
