"""The agent's tools, with argument validation (pydantic, extra fields forbidden).

Tools never talk to the outside world. The only write that touches orders
(`create_return_request`) never executes by itself: it files an approval that a
human must accept in the inbox. There is deliberately no refund tool.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from . import policies, store

ORDER_RE = re.compile(r"^ORD-\d{4}$")
TRACK_RE = re.compile(r"^[A-Z]{2}\d{10}$")
EMAIL_ONLY = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


class ToolError(Exception):
    """Expected, model-visible failure (bad argument, not found, not allowed)."""


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LookupOrderArgs(_Args):
    order_id: str | None = None
    email: str | None = None

    @field_validator("order_id")
    @classmethod
    def _oid(cls, v):
        if v is not None and not ORDER_RE.match(v):
            raise ValueError("order_id must look like ORD-1234")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        if v is not None and not EMAIL_ONLY.match(v):
            raise ValueError("email is not valid")
        return v.lower() if v else v

    @model_validator(mode="after")
    def _one(self):
        if not self.order_id and not self.email:
            raise ValueError("provide order_id or email")
        return self


class CheckShippingArgs(_Args):
    tracking: str

    @field_validator("tracking")
    @classmethod
    def _t(cls, v):
        if not TRACK_RE.match(v):
            raise ValueError("tracking must look like HP1234567890")
        return v


class SearchPolicyArgs(_Args):
    question: str = Field(min_length=3, max_length=300)


class CreateReturnArgs(_Args):
    order_id: str
    items: list[str] = Field(min_length=1, max_length=10)
    reason: str = Field(min_length=3, max_length=300)

    @field_validator("order_id")
    @classmethod
    def _oid(cls, v):
        if not ORDER_RE.match(v):
            raise ValueError("order_id must look like ORD-1234")
        return v


class EscalateArgs(_Args):
    reason: str = Field(min_length=3, max_length=300)


class DraftReplyArgs(_Args):
    body: str = Field(min_length=5, max_length=2000)
    confidence: float = Field(ge=0.0, le=1.0)


@dataclass
class Ctx:
    db: Any
    settings: Any
    conv_id: int
    customer_email: str
    flagged: bool = False


def _parse(ts: str | None):
    return datetime.fromisoformat(ts) if ts else None


def _order_dict(db, ctx: Ctx, row) -> dict:
    items = db.execute("SELECT sku, name, qty, price FROM order_items WHERE order_id=?", (row["id"],)).fetchall()
    out = {
        "order_id": row["id"], "status": row["status"], "placed_at": row["placed_at"][:10], "total": row["total"],
        "tracking": row["tracking"], "items": [dict(i) for i in items],
        "delivered_at": row["delivered_at"][:10] if row["delivered_at"] else None,
        "return_eligible": False, "return_window_ends": None, "existing_return": None,
    }
    if row["delivered_at"]:
        end = _parse(row["delivered_at"]) + timedelta(days=ctx.settings.return_window_days)
        out["return_window_ends"] = end.date().isoformat()
        out["return_eligible"] = datetime.now(timezone.utc) <= end
    ret = db.execute("SELECT rma, status FROM returns WHERE order_id=? ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone()
    pend = db.execute(
        "SELECT id FROM approvals WHERE kind='return_request' AND status='pending' AND json_extract(payload,'$.order_id')=?",
        (row["id"],)).fetchone()
    if ret:
        out["existing_return"] = dict(ret)
    elif pend:
        out["existing_return"] = {"rma": None, "status": "awaiting approval"}
    return out


def _owned_order(db, ctx: Ctx, order_id: str):
    """Orders are only visible to the customer whose email matches the conversation sender."""
    return db.execute(
        "SELECT o.* FROM orders o JOIN customers c ON c.id=o.customer_id WHERE o.id=? AND c.email=?",
        (order_id, ctx.customer_email)).fetchone()


def lookup_order(ctx: Ctx, a: LookupOrderArgs) -> dict:
    db = ctx.db
    if a.email and a.email != ctx.customer_email:
        raise ToolError("email does not match the sender of this conversation")
    if a.order_id:
        row = _owned_order(db, ctx, a.order_id)
        if not row:
            return {"found": False, "message": "No order with that number for this customer."}
        return {"found": True, **_order_dict(db, ctx, row)}
    rows = db.execute(
        "SELECT o.* FROM orders o JOIN customers c ON c.id=o.customer_id WHERE c.email=? ORDER BY o.placed_at DESC",
        (ctx.customer_email,)).fetchall()
    if not rows:
        return {"found": False, "message": "No orders for this customer."}
    return {"found": True, "matched_by": "email", "other_orders": [r["id"] for r in rows[1:]], **_order_dict(db, ctx, rows[0])}


def check_shipping_status(ctx: Ctx, a: CheckShippingArgs) -> dict:
    row = ctx.db.execute(
        "SELECT s.* FROM shipments s JOIN orders o ON o.tracking=s.tracking JOIN customers c ON c.id=o.customer_id "
        "WHERE s.tracking=? AND c.email=?", (a.tracking, ctx.customer_email)).fetchone()
    if not row:
        raise ToolError("tracking number not found for this customer")
    d = dict(row)
    d["events"] = json.loads(d["events"])
    return d


def search_policy(ctx: Ctx, a: SearchPolicyArgs) -> dict:
    return {"results": policies.search(a.question)}


def create_return_request(ctx: Ctx, a: CreateReturnArgs) -> dict:
    """Validate, then file an approval. Nothing is created on the order until a human approves."""
    row = _owned_order(ctx.db, ctx, a.order_id)
    if not row:
        raise ToolError("order not found for this customer")
    order = _order_dict(ctx.db, ctx, row)
    problem = validate_return(order, a.items)
    if problem:
        raise ToolError(problem)
    payload = {"order_id": a.order_id, "items": a.items, "reason": a.reason}
    names = ", ".join(i["name"] for i in order["items"] if i["sku"] in a.items)
    aid = store.create_approval(ctx.db, ctx.conv_id, "return_request", payload, f"Return {names} from {a.order_id}")
    store.set_status(ctx.db, ctx.conv_id, "pending_approval")
    return {"status": "pending_approval", "approval_id": aid, "message": "Return request filed for human approval.", "_terminal": True}


def validate_return(order: dict, skus: list[str]) -> str | None:
    if not order["delivered_at"]:
        return "order has not been delivered yet"
    if not order["return_eligible"]:
        return f"return window closed on {order['return_window_ends']}"
    if order["existing_return"]:
        return "a return already exists or is awaiting approval for this order"
    have = {i["sku"] for i in order["items"]}
    missing = [s for s in skus if s not in have]
    if missing:
        return f"items not on this order: {', '.join(missing)}"
    return None


def escalate_to_human(ctx: Ctx, a: EscalateArgs) -> dict:
    store.set_status(ctx.db, ctx.conv_id, "escalated")
    store.add_step(ctx.db, ctx.conv_id, "guardrail", "escalated", output={"reason": a.reason})
    return {"status": "escalated", "message": "A human agent will take over.", "_terminal": True}


def draft_reply(ctx: Ctx, a: DraftReplyArgs) -> dict:
    """Final step of every run. High confidence is sent; low confidence waits in the inbox."""
    if a.confidence >= ctx.settings.confidence_threshold and not ctx.flagged:
        store.add_message(ctx.db, ctx.conv_id, "agent", a.body)
        store.set_status(ctx.db, ctx.conv_id, "replied")
        return {"status": "sent", "confidence": a.confidence, "_terminal": True}
    store.create_approval(ctx.db, ctx.conv_id, "reply", {"body": a.body, "confidence": a.confidence},
                          f"Low-confidence reply ({a.confidence:.2f}) needs review")
    store.set_status(ctx.db, ctx.conv_id, "pending_approval")
    return {"status": "pending_approval", "confidence": a.confidence, "_terminal": True}


TOOLS = {
    "lookup_order": (LookupOrderArgs, lookup_order,
                     "Look up one of the sender's orders by order_id, or their latest order by email. Returns items, status, tracking and return eligibility."),
    "check_shipping_status": (CheckShippingArgs, check_shipping_status,
                              "Get carrier status, last location, ETA and events for a tracking number."),
    "search_policy": (SearchPolicyArgs, search_policy,
                      "Search the store policy knowledge base (returns, refunds, shipping, delays, regions). Returns snippets with a relevance score."),
    "create_return_request": (CreateReturnArgs, create_return_request,
                              "Request a return for items (SKUs) of a delivered order inside the return window. Requires human approval; nothing happens until a person approves."),
    "escalate_to_human": (EscalateArgs, escalate_to_human,
                          "Hand the conversation to a human agent. Use for anger, legal threats, chargebacks, odd instructions, or anything you cannot resolve."),
    "draft_reply": (DraftReplyArgs, draft_reply,
                    "Write the final reply to the customer with a confidence from 0 to 1. Always call this when the case is resolved."),
}
SAFE_TOOLS = ("search_policy", "escalate_to_human", "draft_reply")  # allowed when a message looks like an injection


def tool_schemas(allowed: tuple[str, ...] | None = None) -> list[dict]:
    out = []
    for name, (model, _fn, desc) in TOOLS.items():
        if allowed is not None and name not in allowed:
            continue
        schema = model.model_json_schema()
        schema.pop("title", None)
        out.append({"name": name, "description": desc, "input_schema": schema})
    return out


def run_tool(ctx: Ctx, name: str, raw_args: dict) -> dict:
    """Validate and run one tool. Raises ToolError for model-visible failures."""
    if name not in TOOLS:
        raise ToolError(f"unknown tool: {name}")
    model, fn, _ = TOOLS[name]
    try:
        args = model.model_validate(raw_args)
    except ValidationError as exc:
        msgs = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'args'}: {e['msg']}" for e in exc.errors())
        raise ToolError(f"invalid arguments: {msgs}") from exc
    return fn(ctx, args)
