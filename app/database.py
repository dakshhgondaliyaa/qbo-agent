"""
Plain-code data layer. No model ever touches this module directly — tools
in app/tools.py call it and return structured results to the agent.
"""
from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "agent.db"
CSV_PATH = Path(__file__).parent.parent / "data" / "customers.csv"

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    customer_id   TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    email         TEXT,
    open_balance  REAL NOT NULL DEFAULT 0,
    qbo_id        TEXT
);

-- Every write the agent makes (real QBO call or mock) lands here first,
-- independent of whatever the model *says* it did. This is what you check
-- to verify a claimed action actually happened.
CREATE TABLE IF NOT EXISTS actions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT DEFAULT CURRENT_TIMESTAMP,
    action_type  TEXT NOT NULL,
    customer_name TEXT,
    amount       REAL,
    description  TEXT,
    qbo_invoice_id TEXT,
    raw_request  TEXT
);
"""


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(force_reload: bool = False) -> None:
    """Create tables and load the CSV if the customers table is empty."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = get_connection()
    conn.executescript(SCHEMA)

    count = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
    if count > 0 and not force_reload:
        conn.close()
        return

    if force_reload:
        conn.execute("DELETE FROM customers")

    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = [
            (r["customer_id"], r["customer_name"], r.get("billing_email", ""), float(r["open_balance"]))
            for r in reader
        ]
    conn.executemany(
        "INSERT OR REPLACE INTO customers (customer_id, customer_name, email, open_balance) "
        "VALUES (?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    conn.close()
    print(f"Loaded {len(rows)} customers from {CSV_PATH.name}")


if __name__ == "__main__":
    init_db(force_reload=True)
