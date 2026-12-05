"""SQLite storage, seeded from the records in data/."""

import json
import sqlite3
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = ROOT / "backend" / "undercover.db"
APPROVAL_LIMIT: float = json.loads((DATA_DIR / "company.json").read_text())[
    "payout_approval_limit"
]

SCHEMA = """
DROP TABLE IF EXISTS claims;
DROP TABLE IF EXISTS events;
DROP TABLE IF EXISTS policies;
DROP TABLE IF EXISTS customers;
DROP TABLE IF EXISTS handlers;
DROP TABLE IF EXISTS plans;
DROP TABLE IF EXISTS add_ons;
CREATE TABLE claims (
    claim_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    data TEXT NOT NULL,
    status TEXT NOT NULL,
    decision TEXT,
    signed_off_by TEXT,
    paid_amount REAL
);
CREATE TABLE events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id TEXT NOT NULL,
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL
);
CREATE TABLE policies (policy_id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE customers (
    customer_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    previous_claims TEXT NOT NULL
);
CREATE TABLE handlers (handler_id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE plans (plan TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE add_ons (add_on TEXT PRIMARY KEY, data TEXT NOT NULL);
"""


def load(name: str) -> Any:
    """Read one JSON file from data/."""
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def seed(conn: sqlite3.Connection) -> None:
    """Rebuild every table from data/, with all claims waiting."""
    plans = load("plans.json")
    with conn:
        conn.executescript(SCHEMA)
        conn.executemany(
            "INSERT INTO claims (claim_id, customer_id, data, status) "
            "VALUES (?, ?, ?, 'waiting')",
            [
                (c["claim_id"], c["customer_id"], json.dumps(c))
                for c in load("claims.json")
            ],
        )
        conn.executemany(
            "INSERT INTO policies VALUES (?, ?)",
            [(p["policy_id"], json.dumps(p)) for p in load("policies.json")],
        )
        conn.executemany(
            "INSERT INTO customers VALUES (?, ?, ?)",
            [
                (c["customer_id"], c["name"], json.dumps(c["previous_claims"]))
                for c in load("customers.json")
            ],
        )
        conn.executemany(
            "INSERT INTO handlers VALUES (?, ?)",
            [(h["handler_id"], json.dumps(h)) for h in load("handlers.json")],
        )
        conn.executemany(
            "INSERT INTO plans VALUES (?, ?)",
            [(p["plan"], json.dumps(p)) for p in plans["plans"]],
        )
        conn.executemany(
            "INSERT INTO add_ons VALUES (?, ?)",
            [(a["add_on"], json.dumps(a)) for a in plans["add_ons"]],
        )


def connect() -> sqlite3.Connection:
    """Open the database, seeding it first if the file is new."""
    is_new = not DB_PATH.exists()
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    if is_new:
        seed(conn)
    return conn
