"""Recompute the main numbers of the paper from the published result tables. It needs only Python 3 and takes a second.

Example: python3 bench/headline.py
"""
import csv, os
from collections import defaultdict

here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results")
runs = list(csv.DictReader(open(f"{here}/all_runs.csv")))
more = list(csv.DictReader(open(f"{here}/additional_runs.csv")))
mean = lambda x: sum(x) / len(x)

def by_design(rows):
    """Mean throughput of every design in every era."""
    d = defaultdict(lambda: defaultdict(list))
    for r in rows: d[r["window"][:4]][r["placement"], r["method"], r.get("brokers") or "10"].append(float(r["tps"]))
    return {era: {k: mean(v) for k, v in x.items()} for era, x in sorted(d.items())}

def show(title, table):
    print(title)
    for era, x in table.items():
        best, worst = max(x, key=x.get), min(x, key=x.get)
        print(f"  {era}  best {' '.join(best[:2]):<18} {x[best]:7.0f}   worst {' '.join(worst[:2]):<18} {x[worst]:7.0f}   gap {100 * (x[best] / x[worst] - 1):4.0f}%")

print(f"{len(runs) + len(more)} runs, {sum(r['valid'] == 'True' for r in runs + more)} valid")
main = by_design(r for r in runs if r["set"] == "main")
show("Main comparison, 10 brokers (transfers per second)", main)
extra = by_design(r for r in more if r["test"] == "brokers")
show("With up to 80 brokers", {era: {**main[era], **extra[era]} for era in main})
show("Plain and token transfers", by_design(r for r in more if r["test"] == "tokens"))
