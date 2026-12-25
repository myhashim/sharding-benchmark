"""Gather the summary.json files of many runs into one table. Usage: collect.py FOLDER results.csv"""
import csv, glob, json, os, sys

rows = []
for f in sorted(glob.glob(f"{sys.argv[1]}/**/summary.json", recursive=True)):
    r = json.load(open(f)); r["repeat"] = f[len(sys.argv[1]):].strip(os.sep).split(os.sep)[0].rsplit("-", 1)[-1]
    r["migrations"] = "+".join(map(str, r.get("migrations", [])))
    r["valid"] = bool(r["finished"] and not r["crashed"] and not r.get("out_of_sequence") and not r.get("view_change_messages")
                      and r.get("confirmed") == r["txs"])
    rows.append(r)
if not rows: sys.exit("no results found")
names = list(dict.fromkeys(k for r in rows for k in r))
with open(sys.argv[2], "w", newline="") as f:
    w = csv.DictWriter(f, names); w.writeheader(); w.writerows(rows)
print(f"{len(rows)} runs, {sum(r['valid'] for r in rows)} valid")
for r in rows:
    if not r["valid"]: print("NOT VALID", r["window"], r["placement"], r["method"], "repeat", r["repeat"])
