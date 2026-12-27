"""Enumerate cross-store comparisons in the Ruth integration harness.

Usage: python3 -BS selection.py /path/to/ruth-c7cb77b > observed.json
Runs two loopback HTTP servers per trace. All users and products are simulated.
"""
from collections import Counter, defaultdict
from contextlib import chdir
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import os
import runpy
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("checkout", type=Path)
root = parser.parse_args().checkout.resolve()
sys.path[:0] = [str(root / "src"), str(root / "libraries/agent-sdk/src")]
os.environ["no_proxy"] = "127.0.0.1,localhost"
with TemporaryDirectory() as workspace, chdir(workspace):
    fixture = runpy.run_path(str(root / "tests/test_ruth_shopping.py"))
Harness = fixture["ShoppingIntegrationTests"]
stores = ("dayform", "stride")
items = {
    site: sorted(p["id"] for p in json.loads(
        (root / "examples" / "shopping" / site / "catalog.json").read_text()
    )) for site in stores
}
assert all(len(v) == 2 for v in items.values())
request = "Compare walking shoes for work, US 9."
question = "Is this cheaper than the first pair? By how much?"


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def trace(first_store, i, j, day, arc, foreground):
    source = stores[1 - stores.index(first_store)]
    first, second = items[first_store][i], items[source][j]
    later = {"dayform": items["dayform"][day], "stride": items["stride"][arc]}
    log = []
    def respond(prompt, session):
        payload = json.loads(prompt.split("Turn data (JSON):\n", 1)[1])
        log.append((session, payload))
        return json.dumps({"reply": "Recorded."})

    test = Harness()
    try:
        test.setUp()
        test.brain = respond
        service = test.new_service()
        service.command(42, "telegram:42", request, "start")
        test.message(first_store, first, "Remember this pair.", message_id="A")
        require(service.poll_once(42) == [], "first poll")
        test.message(source, second, question, message_id="B")
        # Both tabs publish state after B. Drive the independent activity reader first.
        for site in stores:
            test.activity(site, "context", 1, context={"revision": "later",
                          "product_id": later[site], "selected_size": "9"})
            test.activity(site, "presence", 1, state="active" if site == foreground else "inactive")
        require(service.activity.poll_once() == [], "activity poll")
        cache = service.activity.load()["apps"]
        latest = {s: cache[s]["sessions"][test.sessions[s]]["context"]["product_id"] for s in stores}
        require(latest == later, "activity store mismatch")
        require(service.poll_once(42) == [], "second poll")
        require(len(log) == 3 and {k for k, _ in log} == {"telegram:42"}, "session or turn count")
        payload = log[-1][1]
        prev = payload["recent_collaboration"][-1]
        msg = payload["turn"]
        cur = payload["app_activity"]["current_session"]
        a, b = prev["context"]["product"], msg["context"]["product"]
        require((a["id"], b["id"]) == (first, second), "mismatched input selections")
        require(msg["source"] == source and msg["message"]["text"] == question, "source or text")
        require((cur["app_id"], cur["context"]["product_id"]) == (foreground, later[foreground]),
                "foreground mismatch")
        replies = {s: [r["in_reply_to"] for r in test.transcript(s)["outputs"]] for s in stores}
        require(replies == {first_store: ["A"], source: ["B"]}, "return address")
        return dict(first_store=first_store, source=source, first=a["id"], second=b["id"],
                    first_cents=a["total_cents"], second_cents=b["total_cents"],
                    latest=latest, foreground=cur["app_id"], reply_store=next(
                        s for s, ids in replies.items() if "B" in ids))
    finally:
        test.doCleanups()


def capabilities(rows):
    # Predictions may use the two store identities, fixed utterances, size, and both
    # catalogs in every condition. They may not inspect hidden IDs or timing side channels.
    # All combinations are equally weighted, not sampled from a user distribution.
    views = {
        "question_snapshot_only": lambda r: (r["second"],),
        "first_only": lambda r: (r["first"],),
        "first_and_latest": lambda r: (r["first"], r["foreground"],
                                       *(r["latest"][s] for s in stores)),
        "first_and_snapshot": lambda r: (r["first"], r["second"]),
    }
    result = {}
    for name, view in views.items():
        groups = defaultdict(Counter)
        for r in rows:
            key = (r["first_store"], r["source"]) + view(r)
            groups[key][(r["first"], r["second"])] += 1
        result[name] = dict(groups=len(groups), distinct_targets_per_group=sorted(
            {len(counter) for counter in groups.values()}), exact_pair_ceiling=sum(
            max(counter.values()) for counter in groups.values()))
    return result


def outcomes(rows):
    prices = {}
    for r in rows:
        for k in ("first", "second"):
            cost = r[k + "_cents"]
            require(prices.setdefault(r[k], cost) == cost, "unstable price")
    wrong_delta = reversals = wrong_route = wrong_bound_route = 0
    for r in rows:
        true_delta = r["second_cents"] - r["first_cents"]
        substituted = prices[r["latest"][r["source"]]] - r["first_cents"]
        wrong_delta += substituted != true_delta
        reversals += substituted * true_delta < 0
        wrong_route += r["foreground"] != r["source"]
        wrong_bound_route += r["reply_store"] != r["source"]
    return dict(catalog_cents=prices, latest_wrong_difference=wrong_delta,
                latest_wrong_cheaper_pair=reversals, foreground_wrong_route=wrong_route,
                observed_wrong_route=wrong_bound_route)


if __name__ == "__main__":
    rows = [trace(*args) for args in product(stores, range(2), range(2), range(2), range(2), stores)]
    print(json.dumps(dict(n=len(rows), views=capabilities(rows), outcomes=outcomes(rows), traces=rows),
                     indent=2, sort_keys=True))
