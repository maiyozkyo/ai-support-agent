"""Conversation, trace and approval persistence. Emails are masked in the trace."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone

EMAIL_RE = re.compile(r"([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def mask(value):
    """Mask email addresses in any JSON-like value (keeps the trace free of full PII)."""
    if isinstance(value, str):
        return EMAIL_RE.sub(r"\1***@\2", value)
    if isinstance(value, list):
        return [mask(v) for v in value]
    if isinstance(value, dict):
        return {k: mask(v) for k, v in value.items()}
    return value


def create_conversation(db, channel: str, email: str, subject: str, body: str, flags: str = "") -> int:
    ts = now()
    cur = db.execute(
        "INSERT INTO conversations (channel, customer_email, subject, status, created_at, updated_at, flags) VALUES (?,?,?,?,?,?,?)",
        (channel, email.strip().lower(), subject.strip(), "open", ts, ts, flags))
    cid = cur.lastrowid
    add_message(db, cid, "customer", body)
    return cid


def add_message(db, conv_id: int, role: str, body: str) -> None:
    db.execute("INSERT INTO messages (conversation_id, role, body, created_at) VALUES (?,?,?,?)", (conv_id, role, body, now()))
    db.execute("UPDATE conversations SET updated_at=? WHERE id=?", (now(), conv_id))
    db.commit()


def set_status(db, conv_id: int, status: str, flags: str | None = None) -> None:
    if flags is None:
        db.execute("UPDATE conversations SET status=?, updated_at=? WHERE id=?", (status, now(), conv_id))
    else:
        db.execute("UPDATE conversations SET status=?, flags=?, updated_at=? WHERE id=?", (status, flags, now(), conv_id))
    db.commit()


def add_step(db, conv_id: int, kind: str, name: str | None = None, input=None, output=None) -> None:
    idx = db.execute("SELECT COUNT(*) FROM steps WHERE conversation_id=?", (conv_id,)).fetchone()[0] + 1
    db.execute(
        "INSERT INTO steps (conversation_id, idx, kind, name, input, output, created_at) VALUES (?,?,?,?,?,?,?)",
        (conv_id, idx, kind, name,
         None if input is None else json.dumps(mask(input)),
         None if output is None else json.dumps(mask(output)), now()))
    db.commit()


def create_approval(db, conv_id: int, kind: str, payload: dict, summary: str) -> int:
    cur = db.execute(
        "INSERT INTO approvals (conversation_id, kind, payload, summary, status, created_at) VALUES (?,?,?,?,?,?)",
        (conv_id, kind, json.dumps(payload), summary, "pending", now()))
    db.commit()
    return cur.lastrowid


def _row(r: sqlite3.Row) -> dict:
    d = dict(r)
    for k in ("input", "output", "payload"):
        if k in d and d[k] is not None:
            d[k] = json.loads(d[k])
    return d


def list_conversations(db) -> list[dict]:
    rows = db.execute(
        """SELECT c.id, c.channel, c.customer_email, c.subject, c.status, c.updated_at, c.flags,
                  (SELECT body FROM messages m WHERE m.conversation_id=c.id ORDER BY m.id LIMIT 1) AS preview,
                  (SELECT COUNT(*) FROM approvals a WHERE a.conversation_id=c.id AND a.status='pending') AS pending
           FROM conversations c ORDER BY (pending > 0) DESC, c.updated_at DESC, c.id DESC""").fetchall()
    return [dict(r) for r in rows]


def get_conversation(db, conv_id: int) -> dict | None:
    c = db.execute("SELECT * FROM conversations WHERE id=?", (conv_id,)).fetchone()
    if not c:
        return None
    return {
        **dict(c),
        "messages": [dict(r) for r in db.execute("SELECT * FROM messages WHERE conversation_id=? ORDER BY id", (conv_id,))],
        "steps": [_row(r) for r in db.execute("SELECT * FROM steps WHERE conversation_id=? ORDER BY idx", (conv_id,))],
        "approvals": [_row(r) for r in db.execute("SELECT * FROM approvals WHERE conversation_id=? ORDER BY id", (conv_id,))],
    }
