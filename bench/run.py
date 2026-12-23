"""Run one BlockEmulator experiment on this machine and save a one-line summary.

Example: python3 bench/run.py --binary ./emulator --method Relay --shards 8 --nodes 8 --out results/a
"""
import argparse, csv, glob, json, os, platform, subprocess, sys, time

METHODS = {"CLPA_Broker": 0, "CLPA": 1, "Broker": 2, "Relay": 3}
a = argparse.ArgumentParser()
a.add_argument("--binary", required=True); a.add_argument("--method", choices=METHODS, required=True)
a.add_argument("--shards", type=int, required=True); a.add_argument("--nodes", type=int, required=True)
a.add_argument("--data", default="selectedTxs_300K.csv"); a.add_argument("--txs", type=int, default=80000)
a.add_argument("--rate", type=int, default=2000); a.add_argument("--seed", type=int, default=1)
a.add_argument("--slow", type=int, default=1, help="stretch the emulated clock by this factor")
a.add_argument("--set", action="append", default=[], help="extra emulator setting, for example Delay=50")
a.add_argument("--limit", type=int, default=1500, help="stop after this many emulated seconds"); a.add_argument("--out", required=True)
a = a.parse_args()
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
binary, data, out = map(os.path.abspath, (a.binary, a.data, a.out))
if os.path.exists(out): sys.exit(f"{out} already exists")
os.makedirs(out)

cfg = json.load(open(f"{here}/paramsConfig.json"))
cfg.update(ConsensusMethod=METHODS[a.method], TotalDataSize=a.txs, InjectSpeed=a.rate, DatasetFile=data, Seed=a.seed, Slowdown=a.slow)
for kv in a.set:
    k, v = kv.split("=")
    if k not in cfg: sys.exit(f"unknown setting {k}")
    cfg[k] = int(v)
json.dump(cfg, open(f"{out}/paramsConfig.json", "w"), indent=1)
ip = {str(s): {str(n): f"127.0.0.1:{20000 + s*200 + n}" for n in range(a.nodes)} for s in range(a.shards)}
ip["2147483647"] = {"0": "127.0.0.1:19000"}
json.dump(ip, open(f"{out}/ipTable.json", "w"))

os.symlink(f"{here}/broker", f"{out}/broker")   # the emulator reads its broker list from here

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

r = dict(method=a.method, shards=a.shards, nodes=a.nodes, txs=a.txs, rate=a.rate, seed=a.seed, slow=a.slow, settings=" ".join(a.set),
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
    span = (max(c for _, c in tx) - min(p for p, _ in tx)) / 1000
    r.update(confirmed=len(tx), tps=round(len(tx)/span, 1), latency_mean_s=round(sum(lat)/len(lat)/1000, 2),
             latency_p50_s=round(q(50)/1000, 3), latency_p95_s=round(q(95)/1000, 3), latency_p99_s=round(q(99)/1000, 3))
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
