"""Short test for reviewers. It repeats four of the 1,188 runs and compares them with the published results.

Run it from the main folder after setup.sh and windows.py, as README.md explains: python3 bench/check.py
It compares hash placement with relay and with broker processing on the first window of 2016 and of 2024.
A value passes if it is within 5% of the published one, or within 0.5 percentage points for the cross-shard ratio.
"""
import csv, json, os, subprocess, sys

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(root)
published = [r for r in csv.DictReader(open("results/all_runs.csv")) if r["set"] == "main" and r["placement"] == "hash"]
mean = lambda x: sum(x) / len(x)
new, failed = {}, 0
lines = ["| Window | Mechanism | Measure | Published | This machine | Difference | Result |", "|---|---|---|---|---|---|---|"]
for w in ("2016_1", "2024_1"):
    for m in ("Relay", "Broker"):
        out = f"check/{w}-{m}"
        if not os.path.exists(f"{out}/summary.json"):
            print(f"Running {w} with {m}, about 8 to 17 minutes", flush=True)
            subprocess.run([sys.executable, "emulator/bench/run.py", "--binary", "emulator/emulator.bin", "--method", m, "--placement", "hash",
                            "--window", f"windows/{w}", "--shards", "8", "--nodes", "8", "--rate", "4000", "--slow", "4", "--set", "Delay=100",
                            "--set", "JitterRange=50", "--set", "LinkBandwidth=2500000", "--set", "ReconfigTimeGap=50", "--out", out],
                           check=True, stdout=subprocess.DEVNULL)
        r = json.load(open(f"{out}/summary.json"))
        old = [p for p in published if p["window"] == w and p["method"] == m]
        new[w, m] = r.get("tps", 0)
        complete = r["finished"] and not r["crashed"] and r.get("confirmed") == r["txs"]
        failed += not complete
        lines.append(f"| {w} | {m} | Transfers confirmed | {old[0]['confirmed']} | {r.get('confirmed', 0)} | | {'pass' if complete else 'FAIL'} |")
        for name, key in (("Throughput (transfers per second)", "tps"), ("Average latency (s)", "latency_mean_s"), ("Cross-shard ratio (%)", "cross_shard")):
            a, b = mean([float(p[key]) for p in old]), r.get(key, 0)
            if key == "cross_shard": a, b = 100 * a, 100 * b; ok, diff = abs(b - a) <= 0.5, f"{b - a:+.2f} points"
            else: ok, diff = abs(b / a - 1) <= 0.05, f"{100 * (b / a - 1):+.1f}%"
            failed += not ok
            lines.append(f"| {w} | {m} | {name} | {a:.1f} | {b:.1f} | {diff} | {'pass' if ok else 'FAIL'} |")
print("\n".join(lines) + "\n")
for w in ("2016_1", "2024_1"):
    if new[w, "Relay"]: print(f"{w[:4]}: broker processing is {100 * (new[w, 'Broker'] / new[w, 'Relay'] - 1):.0f}% faster than relay processing.\n")
print("All values agree with the published results." if not failed else f"{failed} values are outside the range.")
sys.exit(1 if failed else 0)
