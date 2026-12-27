"""Check the saved trace data offline, optionally repeating all loopback replays."""
import argparse
from collections import Counter, defaultdict
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

base = Path(__file__).resolve().parent
p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--replay", action="store_true", help="Run both local HTTP scripts as well")
# The source bundle puts the harness in study/ruth. The public repository
# keeps these scripts at examples/shopping/replay.
default_root = base / "ruth" if (base / "ruth").is_dir() else base.parent.parent.parent
p.add_argument("--root", type=Path, default=default_root, help="Override the Ruth checkout path")
opts = p.parse_args()


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(name):
    return json.loads((base / (name + ".json")).read_text())


goods = {"dayform": ("day-one", "day-one-lite"), "stride": ("arc-01", "arc-02")}
prices = {"day-one": 10780, "day-one-lite": 8580, "arc-01": 9790, "arc-02": 12320}
grid = read("selection")
rows = grid["traces"]
universe = {(a, i, j, d, s, f) for a in goods for b in goods if a != b
            for i,j,d,s,f in product(goods[a], goods[b], goods['dayform'], goods['stride'], goods)}
actual = set()
counts = Counter()
classes = [defaultdict(Counter) for _ in range(4)]
for r in rows:
    a,b = r["first"],r["second"]
    orig,src,fg = r["first_store"],r["source"],r["foreground"]
    d,s = r["latest"]["dayform"],r["latest"]["stride"]
    check(orig != src and b in goods[src], "source")
    actual.add((orig,a,b,d,s,fg))
    check(r["reply_store"] == src, "reply")
    check((r["first_cents"],r["second_cents"]) == (prices[a], prices[b]), "price")
    new = r["latest"][src]
    counts[src != fg, new != b] += 1
    counts["amount"] += prices[new] != prices[b]
    counts["reversal"] += (prices[b] < prices[a]) != (prices[new] < prices[a])
    counts["foreground"] += src != fg
    for view, value in zip(classes, [(b,), (a,), (a,d,s,fg), (a,b)]):
        view[(orig,src)+value][(a,b)] += 1
check(actual == universe and len(rows) == len(universe) == grid["n"] == 64, "grid")
check(all(counts[x] == 16 for x in product([False,True],repeat=2)), "independent conditions")
check([counts[k] for k in ("amount","reversal","foreground")] == [32,16,32], "substitutions")
views = ["question_snapshot_only","first_only","first_and_latest","first_and_snapshot"]
for k,groups,n,cap in zip(views, classes,[4,4,32,8],[32,32,32,64]):
    check(len(groups) == n and n == grid["views"][k]["groups"], k)
    score = sum(v.most_common(1)[0][1] for v in groups.values())
    check(score == cap == grid["views"][k]["exact_pair_ceiling"], k)
check(grid["outcomes"] == dict(catalog_cents=prices,foreground_wrong_route=32,
      latest_wrong_cheaper_pair=16,latest_wrong_difference=32,observed_wrong_route=0),"outcomes")
orders = read("shopping")
check(orders["receipt"] == orders["telegram_only"]["receipt"], "mismatched orders")
check(orders["receipt"]["total_cents"] == 10780 and orders["receipt"]["simulated"], "total")
check(orders["stored_orders"] == orders["telegram_only"]["stored_orders"] == 1, "order count")
check(orders["telegram_only"]["browser_sessions"] == 0, "direct order")
check(orders["order_requests"] == 2 and orders["distinct_order_keys"] == 1, "recovery")
check(orders["receipt_notifications_to_stub"] == 1, "notifications")
check(orders["reply_ids_by_store"] == {"dayform":["A","C"],"stride":["B"]}, "routes")
leak = orders["disclosure_check"]
check(leak["share_preferences"] is False and leak["shared_context"] == {} and
      "$120" in leak["delivered_text"], "prose check")
print("PASS: 64 traces, all four views, both order paths and the disclosure check.")
if opts.replay:
    for name in ["shopping","selection"]:
        out = subprocess.check_output([sys.executable,"-BS",str(base/(name+".py")),
                                       str(opts.root.resolve())], cwd=base)
        check(json.loads(out) == read(name), name + " differs from saved data")
        print("PASS: " + name + ".py reproduced " + name + ".json")
