import pytest

from app import store, tools
from app.tools import ToolError, run_tool


def test_lookup_order_by_id_and_email(ctx):
    r = run_tool(ctx, "lookup_order", {"order_id": "ORD-1002"})
    assert r["found"] and r["return_eligible"] and r["items"][0]["sku"] == "CER-110"
    r = run_tool(ctx, "lookup_order", {"email": "maya.chen@example.com"})
    assert r["matched_by"] == "email" and r["order_id"] == "ORD-1001"


def test_lookup_order_hides_other_customers(ctx):
    assert run_tool(ctx, "lookup_order", {"order_id": "ORD-1003"})["found"] is False
    with pytest.raises(ToolError, match="does not match"):
        run_tool(ctx, "lookup_order", {"email": "daniel.okafor@example.com"})


def test_argument_validation(ctx):
    for name, args in [("lookup_order", {}), ("lookup_order", {"order_id": "1001"}),
                       ("check_shipping_status", {"tracking": "abc"}), ("search_policy", {"question": "x"}),
                       ("create_return_request", {"order_id": "ORD-1002", "items": [], "reason": "no"}),
                       ("lookup_order", {"order_id": "ORD-1002", "extra": 1}), ("nope", {})]:
        with pytest.raises(ToolError):
            run_tool(ctx, name, args)


def test_check_shipping_status(ctx):
    r = run_tool(ctx, "check_shipping_status", {"tracking": "HP4829103746"})
    assert r["status"] == "in_transit" and len(r["events"]) == 3
    with pytest.raises(ToolError):  # belongs to another customer
        run_tool(ctx, "check_shipping_status", {"tracking": "HP7730184422"})


def test_search_policy(ctx):
    top = run_tool(ctx, "search_policy", {"question": "how long do I have to return an item"})["results"][0]
    assert top["id"] == "returns"
    assert run_tool(ctx, "search_policy", {"question": "zzzz qqqq"})["results"] == []


def test_create_return_request_only_files_an_approval(ctx, db):
    r = run_tool(ctx, "create_return_request", {"order_id": "ORD-1002", "items": ["CER-110"], "reason": "wrong size"})
    assert r["status"] == "pending_approval"
    assert db.execute("SELECT COUNT(*) FROM returns").fetchone()[0] == 0
    a = db.execute("SELECT * FROM approvals").fetchone()
    assert a["status"] == "pending" and a["kind"] == "return_request"
    # a second request for the same order is refused while one is waiting
    with pytest.raises(ToolError, match="already"):
        run_tool(ctx, "create_return_request", {"order_id": "ORD-1002", "items": ["WAL-045"], "reason": "changed mind"})


@pytest.mark.parametrize("order,items,msg", [
    ("ORD-1001", ["LIN-201"], "not been delivered"),
    ("ORD-1002", ["XXX-000"], "not on this order"),
])
def test_create_return_request_rejects_ineligible(ctx, order, items, msg):
    with pytest.raises(ToolError, match=msg):
        run_tool(ctx, "create_return_request", {"order_id": order, "items": items, "reason": "because"})


def test_return_window_closed(db, settings):
    cid = store.create_conversation(db, "email", "daniel.okafor@example.com", "t", "hello there")
    c = tools.Ctx(db=db, settings=settings, conv_id=cid, customer_email="daniel.okafor@example.com")
    with pytest.raises(ToolError, match="window closed"):
        run_tool(c, "create_return_request", {"order_id": "ORD-1003", "items": ["CIS-300"], "reason": "too heavy"})


def test_escalate_to_human(ctx, db):
    run_tool(ctx, "escalate_to_human", {"reason": "customer is threatening legal action"})
    assert db.execute("SELECT status FROM conversations").fetchone()[0] == "escalated"


def test_draft_reply_confidence_gate(ctx, db):
    run_tool(ctx, "draft_reply", {"body": "All good, it ships tomorrow.", "confidence": 0.9})
    assert db.execute("SELECT status FROM conversations").fetchone()[0] == "replied"
    run_tool(ctx, "draft_reply", {"body": "Not sure about this one.", "confidence": 0.4})
    assert db.execute("SELECT status FROM approvals WHERE kind='reply'").fetchone()[0] == "pending"
