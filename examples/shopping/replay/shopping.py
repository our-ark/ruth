"""Replay two purchase paths and a separate disclosure check in local UAAP stores.

Run with python3 -BS shopping.py /path/to/ruth from this script's directory.
Uses the integration harness and both SDKs at Ruth revision c7cb77b.
No live model, real messaging, payments, or persistent accounts.
"""
import argparse
import json
import os
import runpy
import sys
from threading import Thread
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("checkout", type=Path)
root = parser.parse_args().checkout.resolve()
sys.path[:0] = [str(root / "src"), str(root / "libraries/agent-sdk/src")]
os.environ["no_proxy"] = "127.0.0.1,localhost"
# Run from an empty working directory, with both SDKs loaded from this checkout.
with TemporaryDirectory() as work, chdir(work):
    fixture = runpy.run_path(str(root / "tests/test_ruth_shopping.py"))
Harness = fixture["ShoppingIntegrationTests"]
ShoppingError = fixture["ShoppingError"]
REQUEST = "Walking shoes for work, US 9, up to $120 total. I like a roomy toe box."
ORDER = "Please place a simulated order for one Day One in US 9, up to $120 total."


def check(ok, reason):
    if not ok:
        raise AssertionError(reason)


class Script:
    """Stand in for model decisions. The apps supply the actual catalog facts."""
    def __init__(self, stride_reply="The first is roomier. This one costs less."):
        self.calls = []
        self.stride_reply = stride_reply

    def __call__(self, prompt, session):
        data = json.loads(prompt.split("Turn data (JSON):\n", 1)[1])
        self.calls.append((session, data))
        turn = data["turn"]
        if turn["source"] == "telegram" and turn["message"]["text"] == REQUEST:
            return json.dumps({"reply": "Compare these two pairs.", "recommendations": [
                {"app_id": "dayform", "product_id": "day-one"},
                {"app_id": "stride", "product_id": "arc-01"}]})
        if turn["message"]["text"] == ORDER:
            if data.get("current_request_order"):
                return json.dumps({"reply": "Order received."})
            # The Telegram instruction names the shoe and size explicitly.
            if turn["source"] == "telegram":
                app, item, size = "dayform", "day-one", "9"
            else:
                app = turn["source"]
                item, size = turn["context"]["product_id"], turn["context"]["selected_size"]
            return json.dumps({"tool": "orderProduct", "app_id": app,
                               "arguments": {"product_id": item, "size": size,
                                             "quantity": 1, "max_total_cents": 12000}})
        # Keep the proposed fields constant across stores and disclosure conditions.
        return json.dumps({"reply": "Pair noted." if turn["source"] == "dayform"
                           else self.stride_reply,
                           "shared_context": {"budget_cents": 12000, "size": "9",
                                              "purpose": "walk to work"}})


def stored_orders(t, store):
    with t.servers[store].store.transaction() as db:
        return [json.loads(row[0]) for row in db.execute("SELECT body FROM orders")]


def start(t, responder=None):
    t.brain = responder or Script()
    service = t.new_service()
    links = service.command(42, "telegram:42", REQUEST, "start")
    check(all("product=" + p in links for p in ("day-one", "arc-01")), "Missing links")
    albums = []
    def record(chat, photos, caption):
        albums.append((chat, len(photos), caption))
        return {"message_ids": [1, 2]}
    check(service.deliver_photos(42, "start", record).delivered, "Missing recommendation album")
    check(len(albums) == 1 and albums[0][:2] == (42, 2) and
          all(fact in albums[0][2] for fact in ("product=day-one", "product=arc-01",
                                                "$107.80", "$97.90")), "Album mismatch")
    check(not any(stored_orders(t, k) for k in t.apps), "Recommendation placed an order")
    return service


class NoBrowser(Harness):
    """Start the same stores without calling /ui/connect or creating UI sessions."""
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.servers, self.apps, self.records, self.notifications = {}, {}, [], []
        for app in ("dayform", "stride"):
            folder = root / "examples" / "shopping" / app
            catalog = json.loads((folder / "catalog.json").read_text())
            store = fixture["CollaborationStore"](self.root / f"{app}.sqlite", app, catalog)
            server = fixture["AppServer"](("127.0.0.1", 0), store=store, agent_token=f"agent-{app}",
                        connect_token=f"browser-{app}", static_dir=folder, public_origin="http://127.0.0.1:0")
            server.public_origin = f"http://127.0.0.1:{server.server_port}"
            self.addCleanup(server.server_close)
            Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
            self.addCleanup(server.shutdown)
            self.servers[app] = server
            self.apps[app] = fixture["AppConnection"](app, app, server.public_origin,
                                                       f"agent-{app}", f"browser-{app}")


def telegram_only(t):
    service = start(t)
    text = service.telegram(42, ORDER, "order-in-chat")
    rows = stored_orders(t, "dayform")
    check(len(rows) == 1 and not stored_orders(t, "stride"), "Unexpected order count")
    receipt = rows[0]
    check(receipt["order_id"] in text and "$107.80" in text, "Missing Telegram receipt")
    check({key for key, _ in t.brain.calls} == {"telegram:42"} and
          all(data["turn"]["source"] == "telegram" for _, data in t.brain.calls),
          "Unexpected session or non-Telegram message")
    sessions = 0
    for server in t.servers.values():
        with server.store.transaction() as db:
            sessions += db.execute("SELECT count(*) FROM sessions").fetchone()[0]
    check(sessions == 0, "Unexpected browser session")
    return {"browser_sessions": sessions, "stored_orders": len(rows), "runtime_sessions": 1,
            "receipt_returned_in_chat": True,
            "receipt": {k: receipt[k] for k in ("app_id", "product_id", "size", "total_cents",
                                                "currency", "simulated", "status")}}


def exercise(t):
    service = start(t)
    t.message("dayform", "day-one", "Remember this pair.", message_id="A")
    check(service.poll_once(42) == [], "DAYFORM poll failed")
    t.message("stride", "arc-01", "Is this as roomy as the first pair?",
              message_id="B", share=True)
    # A new activity event arrives after B but before the responder reads B.
    t.activity("dayform", "context", 1, context={"revision": "later",
               "product_id": "day-one-lite", "selected_size": "9"})
    t.activity("dayform", "presence", 1, state="active")
    check(service.activity.poll_once() == [], "Activity poll failed")
    check(service.poll_once(42) == [], "STRIDE poll failed")
    b = t.brain.calls[-1][1]
    current = b["turn"]["context"]["product"]
    earlier = b["recent_collaboration"][-1]["context"]["product"]
    latest = b["app_activity"]["current_session"]["context"]["product_id"]
    check((earlier["id"], current["id"], latest) == ("day-one", "arc-01", "day-one-lite"),
          "Wrong previous, selected or currently visible shoe")
    check((earlier["fit"], current["fit"]) == ("roomy", "standard"), "Catalog fit changed")
    check((earlier["total_cents"], current["total_cents"]) == (10780, 9790), "Prices changed")
    check(b["current_task"]["request"] == REQUEST, "Original constraints missing")
    outputs = {app: t.transcript(app)["outputs"] for app in t.apps}
    check([[o["in_reply_to"] for o in outputs[k]] for k in ("dayform", "stride")]
          == [["A"], ["B"]], "Wrong reply destination")
    fields = {k: v[0]["shared_context"] for k, v in outputs.items()}
    check(fields == {"dayform": {}, "stride": {"budget_cents": 12000, "size": "9",
          "purpose": "walk to work"}}, "Wrong structured disclosures")
    check(not any(stored_orders(t, k) for k in t.apps), "Unexpected order before request")
    # The store commits. Discard its first successful HTTP response and restart the service.
    requests = []
    def effect(fn, *args, **kwargs):
        response = fn(*args, **kwargs)
        if args and args[0] == "/orders":
            requests.append((dict(args[1]), response["order_id"]))
            if len(requests) == 1:
                raise ShoppingError("simulated lost order response", retryable=True)
        return response

    t.message("dayform", "day-one", ORDER, message_id="C")
    errors = t.new_service(effect=effect).poll_once(42)
    check(errors and "simulated lost order response" in str(errors), "Failure not injected")
    check(len(stored_orders(t, "dayform")) == 1, "First request failed to commit")
    check(t.new_service(effect=effect).poll_once(42) == [], "Recovery failed")
    check(len(requests) == 2 and requests[0] == requests[1], "Different request or receipt")
    rows = stored_orders(t, "dayform")
    check(len(rows) == 1 and not stored_orders(t, "stride"), "Unexpected order count")
    receipt = rows[0]
    check(receipt["simulated"] and receipt["product_id"] == "day-one" and
          receipt["size"] == "9" and receipt["total_cents"] == 10780, "Wrong order")
    dayform = t.transcript("dayform")["outputs"]
    check([o["in_reply_to"] for o in dayform] == ["A", "C"] and
          receipt["order_id"] in dayform[-1]["text"], "Missing receipt in source session")
    notices = [msg for chat, msg, _ in t.notifications
               if chat == 42 and receipt["order_id"] in msg]
    check(len(notices) == 1 and "$107.80" in notices[0], "Notification mismatch")
    check({key for key, _ in t.brain.calls} == {"telegram:42"}, "Session changed")
    return {"prior_product": earlier["id"], "message_product": current["id"],
            "later_activity_product": latest, "price_difference_cents":
            earlier["total_cents"] - current["total_cents"], "shared_context": fields,
            "reply_ids_by_store": {k: [o["in_reply_to"] for o in t.transcript(k)["outputs"]]
                                   for k in t.apps},
            "runtime_sessions": len({key for key, _ in t.brain.calls}),
            "order_requests": len(requests), "distinct_order_keys":
            len({req["idempotency_key"] for req, _ in requests}),
            "stored_orders": len(rows), "receipt_notifications_to_stub": len(notices),
            "receipt": {k: receipt[k] for k in ("app_id", "product_id", "size", "total_cents",
                                                "currency", "simulated", "status")}}


def disclosure(t):
    """Check what STRIDE actually stores when the scripted reply repeats a budget."""
    text = "Your budget is $120 and you walk to work."
    service = start(t, Script(stride_reply=text))
    t.message("stride", "arc-01", "How about these?", message_id="no-share", share=False)
    check(service.poll_once(42) == [], "Disclosure poll failed")
    turn = t.brain.calls[-1][1]["turn"]
    check(turn["source"] == "stride" and turn["share_preferences"] is False,
          "Expected STRIDE to report no opt-in")
    outputs = t.transcript("stride")["outputs"]
    check(len(outputs) == 1 and outputs[0]["in_reply_to"] == "no-share",
          "Wrong disclosure reply or session")
    reply = outputs[0]
    check(reply["shared_context"] == {}, "Structured preferences reached the store")
    check(reply["text"] == text, "The store did not receive the scripted prose verbatim")
    check(not t.transcript("dayform")["outputs"] and
          not any(stored_orders(t, k) for k in t.apps), "Unexpected reply or order")
    return {"store": turn["source"], "share_preferences": turn["share_preferences"],
            "shared_context": reply["shared_context"], "delivered_text": reply["text"]}


def run(test, path):
    try:
        test.setUp()
        return path(test)
    finally:
        test.doCleanups()


if __name__ == "__main__":
    direct = run(NoBrowser(), telegram_only)
    result = run(Harness(), exercise)
    check(direct["receipt"] == result["receipt"], "Order facts differ across paths")
    result["telegram_only"] = direct
    result["disclosure_check"] = run(Harness(), disclosure)
    print(json.dumps(result, indent=2, sort_keys=True))
