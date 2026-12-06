"""FastAPI app: inbox API, approval endpoints and the static inbox UI."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import agent, db as dbm, store
from .config import Settings
from .providers import make_provider
from .seed import seed_demo_inbox

STATIC = Path(__file__).parent / "static"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")


class Incoming(BaseModel):
    channel: str = Field(default="email", pattern="^(email|chat)$")
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$", max_length=120)
    subject: str = Field(default="(no subject)", max_length=150)
    body: str = Field(min_length=3, max_length=3000)


def create_app(settings: Settings | None = None, provider=None) -> FastAPI:
    settings = settings or Settings()
    conn = dbm.connect(settings.db_path)
    dbm.init_schema(conn)
    if settings.reset_on_start:
        dbm.reset(conn)
    provider = provider or make_provider(settings)
    if conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0:
        dbm.seed_reference_data(conn)
        seed_demo_inbox(conn, make_provider(Settings(llm_provider="mock")), settings)

    app = FastAPI(title="AI support agent demo")

    @app.get("/api/health")
    def health():
        return {"ok": True, "provider": provider.name}

    @app.get("/api/conversations")
    def conversations():
        return store.list_conversations(conn)

    @app.get("/api/conversations/{cid}")
    def conversation(cid: int):
        c = store.get_conversation(conn, cid)
        if not c:
            raise HTTPException(404, "conversation not found")
        return c

    @app.post("/api/conversations", status_code=201)
    def incoming(msg: Incoming):
        cid = agent.handle_incoming(conn, provider, settings, msg.channel, msg.email, msg.subject, msg.body)
        return store.get_conversation(conn, cid)

    @app.post("/api/approvals/{aid}/{decision}")
    def decide(aid: int, decision: str):
        if decision not in ("approve", "reject"):
            raise HTTPException(404, "unknown decision")
        row = conn.execute("SELECT * FROM approvals WHERE id=?", (aid,)).fetchone()
        if not row:
            raise HTTPException(404, "approval not found")
        if row["status"] != "pending":
            raise HTTPException(409, f"already {row['status']}")
        return _decide(conn, settings, row, decision)

    @app.post("/api/reset")
    def reset():
        dbm.reset(conn)
        dbm.seed_reference_data(conn)
        seed_demo_inbox(conn, make_provider(Settings(llm_provider="mock")), settings)
        return {"ok": True}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    return app


def _decide(conn, settings, row, decision: str):
    from . import tools

    payload = json.loads(row["payload"])
    cid = row["conversation_id"]
    status = "approved" if decision == "approve" else "rejected"
    conv = store.get_conversation(conn, cid)
    if decision == "approve" and row["kind"] == "return_request":
        # Re-validate at execution time: the world may have changed since the request was filed.
        ctx = tools.Ctx(db=conn, settings=settings, conv_id=cid, customer_email=conv["customer_email"])
        orow = tools._owned_order(conn, ctx, payload["order_id"])
        order = tools._order_dict(conn, ctx, orow) if orow else None
        existing = conn.execute("SELECT COUNT(*) FROM returns WHERE order_id=?", (payload["order_id"],)).fetchone()[0]
        problem = "order not found" if not order else ("a return already exists" if existing else tools.validate_return({**order, "existing_return": None}, payload["items"]))
        if problem:
            store.add_step(conn, cid, "guardrail", "approval_blocked", output={"reason": problem})
            raise HTTPException(409, problem)
        n = conn.execute("SELECT COUNT(*) FROM returns").fetchone()[0] + 1
        rma = f"RMA-{5000 + n}"
        conn.execute("INSERT INTO returns (rma, order_id, items, reason, status, created_at) VALUES (?,?,?,?,?,?)",
                     (rma, payload["order_id"], json.dumps(payload["items"]), payload["reason"], "approved", store.now()))
        conn.commit()
        store.add_step(conn, cid, "approval", "create_return_request", input=payload, output={"decision": "approved", "rma": rma})
        store.add_message(conn, cid, "agent",
                          f"Hi,\n\nYour return {rma} for order {payload['order_id']} is approved. A prepaid label is on its way to your email. "
                          "Once the parcel reaches us, your refund goes back to the original payment method within 5 to 7 business days.\n\nKind regards,\nHarbor & Pine Support")
        new_status = "resolved"
    elif decision == "approve":  # low-confidence reply
        store.add_step(conn, cid, "approval", "draft_reply", output={"decision": "approved"})
        store.add_message(conn, cid, "agent", payload["body"])
        new_status = "replied"
    else:
        store.add_step(conn, cid, "approval", row["kind"], input=payload if row["kind"] == "return_request" else None,
                       output={"decision": "rejected"})
        new_status = "escalated"
    conn.execute("UPDATE approvals SET status=?, decided_at=? WHERE id=?", (status, store.now(), row["id"]))
    conn.commit()
    store.set_status(conn, cid, new_status)
    return store.get_conversation(conn, cid)


def get_app() -> FastAPI:  # `uvicorn app.main:get_app --factory`
    return create_app()
