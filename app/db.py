"""SQLite schema and fictional demo data (all addresses use example.com)."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS orders (
  id TEXT PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id), status TEXT NOT NULL,
  placed_at TEXT NOT NULL, delivered_at TEXT, tracking TEXT, total REAL NOT NULL);
CREATE TABLE IF NOT EXISTS order_items (
  id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id), sku TEXT NOT NULL,
  name TEXT NOT NULL, qty INTEGER NOT NULL, price REAL NOT NULL);
CREATE TABLE IF NOT EXISTS shipments (
  tracking TEXT PRIMARY KEY, carrier TEXT NOT NULL, status TEXT NOT NULL, eta TEXT,
  last_location TEXT, last_update TEXT, events TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS conversations (
  id INTEGER PRIMARY KEY, channel TEXT NOT NULL, customer_email TEXT NOT NULL, subject TEXT NOT NULL,
  status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, flags TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL REFERENCES conversations(id),
  role TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS steps (
  id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL REFERENCES conversations(id),
  idx INTEGER NOT NULL, kind TEXT NOT NULL, name TEXT, input TEXT, output TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL REFERENCES conversations(id),
  kind TEXT NOT NULL, payload TEXT NOT NULL, summary TEXT NOT NULL, status TEXT NOT NULL,
  created_at TEXT NOT NULL, decided_at TEXT);
CREATE TABLE IF NOT EXISTS returns (
  id INTEGER PRIMARY KEY, rma TEXT NOT NULL UNIQUE, order_id TEXT NOT NULL, items TEXT NOT NULL,
  reason TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL);
"""


def connect(path: str) -> sqlite3.Connection:
    if path != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    db = sqlite3.connect(path, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_schema(db: sqlite3.Connection) -> None:
    db.executescript(SCHEMA)
    db.commit()


def reset(db: sqlite3.Connection) -> None:
    for t in ("returns", "approvals", "steps", "messages", "conversations", "shipments", "order_items", "orders", "customers"):
        db.execute(f"DELETE FROM {t}")
    db.commit()


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def seed_reference_data(db: sqlite3.Connection, now: datetime | None = None) -> None:
    """Fictional customers, orders and shipments. Dates are relative to `now`."""
    now = now or datetime.now(timezone.utc)
    d = lambda days: _iso(now - timedelta(days=days))
    customers = [
        (1, "Maya Chen", "maya.chen@example.com"),
        (2, "Daniel Okafor", "daniel.okafor@example.com"),
        (3, "Sofia Alvarez", "sofia.alvarez@example.com"),
        (4, "Liam Novak", "liam.novak@example.com"),
    ]
    db.executemany("INSERT INTO customers VALUES (?,?,?)", customers)
    orders = [
        ("ORD-1001", 1, "shipped", d(3), None, "HP4829103746", 64.0),
        ("ORD-1002", 1, "delivered", d(10), d(6), "HP1120094455", 70.0),
        ("ORD-1003", 2, "delivered", d(52), d(45), "HP5567120983", 59.0),
        ("ORD-1004", 2, "processing", d(0), None, None, 24.0),
        ("ORD-1005", 3, "delivered", d(7), d(3), "HP9034411267", 36.0),
        ("ORD-1006", 4, "shipped", d(9), None, "HP7730184422", 28.0),
    ]
    db.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?,?)", orders)
    items = [
        ("ORD-1001", "LIN-201", "Linen Throw Blanket", 1, 64.0),
        ("ORD-1002", "CER-110", "Ceramic Pour-Over Set", 1, 48.0),
        ("ORD-1002", "WAL-045", "Walnut Coaster Set", 1, 22.0),
        ("ORD-1003", "CIS-300", "Cast Iron Skillet", 1, 59.0),
        ("ORD-1004", "CAN-020", "Canvas Tote", 1, 24.0),
        ("ORD-1005", "BWX-077", "Beeswax Candle Trio", 1, 36.0),
        ("ORD-1006", "WOO-015", "Wool Beanie", 1, 28.0),
    ]
    db.executemany("INSERT INTO order_items (order_id, sku, name, qty, price) VALUES (?,?,?,?,?)", items)
    ev = lambda *rows: json.dumps([{"at": a, "event": e} for a, e in rows])
    ships = [
        ("HP4829103746", "Harbor Parcel", "in_transit", _iso(now + timedelta(days=2))[:10], "Columbus, OH hub", d(0),
         ev((d(3), "Label created"), (d(2), "Picked up"), (d(0), "Arrived at Columbus, OH hub"))),
        ("HP1120094455", "Harbor Parcel", "delivered", None, "Front door", d(6),
         ev((d(9), "Picked up"), (d(6), "Delivered"))),
        ("HP5567120983", "Harbor Parcel", "delivered", None, "Front door", d(45), ev((d(48), "Picked up"), (d(45), "Delivered"))),
        ("HP9034411267", "Harbor Parcel", "delivered", None, "Parcel locker", d(3), ev((d(6), "Picked up"), (d(3), "Delivered"))),
        ("HP7730184422", "Harbor Parcel", "delayed", _iso(now + timedelta(days=4))[:10], "Memphis, TN hub", d(6),
         ev((d(9), "Picked up"), (d(6), "Arrived at Memphis, TN hub"), (d(4), "Delay: weather at hub"))),
    ]
    db.executemany("INSERT INTO shipments VALUES (?,?,?,?,?,?,?)", ships)
    db.commit()
