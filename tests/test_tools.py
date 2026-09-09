"""
These tests exercise the plain-code layer directly — no Claude Agent SDK,
no network, no model call. That's deliberate: what needs verifying here is
that the arithmetic and the QBO write are correct, not that the model can
phrase a sentence. The model layer is checked separately, by hand, in the
Loom (see README "How do you know the second answer is correct").
"""
import sqlite3

import pytest

from app.qbo_client import MockQBOClient
from app.tools import create_invoice_tool, query_balances_over

SCHEMA = """
CREATE TABLE customers (
    customer_id TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    email TEXT,
    open_balance REAL NOT NULL DEFAULT 0,
    qbo_id TEXT
);
CREATE TABLE actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT DEFAULT CURRENT_TIMESTAMP,
    action_type TEXT,
    customer_name TEXT,
    amount REAL,
    description TEXT,
    qbo_invoice_id TEXT,
    raw_request TEXT
);
"""


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    c.executemany(
        "INSERT INTO customers (customer_id, customer_name, email, open_balance) VALUES (?,?,?,?)",
        [
            ("CUST-0001", "Acme Consulting", "ap@acme.com", 1250.00),
            ("CUST-0002", "Globex Holdings", "ap@globex.com", 16202.37),
            ("CUST-0003", "Initech Group", "ap@initech.com", 9999.99),
            ("CUST-0004", "Umbrella Partners", "ap@umbrella.com", 10000.01),
            ("CUST-0005", "Zero Balance Co", "ap@zero.com", 0.0),
        ],
    )
    c.commit()
    yield c
    c.close()


# --- Request 1: create an invoice -------------------------------------------------

def test_create_invoice_for_known_customer(conn):
    qbo = MockQBOClient(conn)
    result = create_invoice_tool(qbo, "Acme Consulting", 4500.00, "September consulting work")

    assert result.customer_name == "Acme Consulting"
    assert result.amount == 4500.00
    assert result.qbo_invoice_id.startswith("MOCK-INV-")

    row = conn.execute("SELECT open_balance FROM customers WHERE customer_name = 'Acme Consulting'").fetchone()
    assert row["open_balance"] == pytest.approx(1250.00 + 4500.00)

    logged = conn.execute("SELECT * FROM actions WHERE action_type = 'create_invoice'").fetchone()
    assert logged is not None
    assert logged["amount"] == 4500.00


def test_create_invoice_unknown_customer_raises(conn):
    qbo = MockQBOClient(conn)
    with pytest.raises(ValueError, match="No customer found"):
        create_invoice_tool(qbo, "Nonexistent Corp", 100.0, "test")


def test_create_invoice_rejects_nonpositive_amount(conn):
    qbo = MockQBOClient(conn)
    with pytest.raises(ValueError, match="positive"):
        create_invoice_tool(qbo, "Acme Consulting", 0, "test")


# --- Request 2: balances over a threshold -----------------------------------------

def test_query_balances_over_threshold(conn):
    result = query_balances_over(conn, 10000.00)

    names = {c["customer_name"] for c in result.matching_customers}
    assert names == {"Globex Holdings", "Umbrella Partners"}
    assert result.total_outstanding == pytest.approx(16202.37 + 10000.01)


def test_query_balances_boundary_is_strictly_greater_than(conn):
    # Umbrella Partners is 10000.01 -> included. A customer at exactly
    # 10000.00 should NOT be included ("more than $10,000" is strict).
    conn.execute("UPDATE customers SET open_balance = 10000.00 WHERE customer_name = 'Initech Group'")
    conn.commit()
    result = query_balances_over(conn, 10000.00)
    names = {c["customer_name"] for c in result.matching_customers}
    assert "Initech Group" not in names


def test_query_balances_none_over_threshold_returns_empty(conn):
    result = query_balances_over(conn, 1_000_000.00)
    assert result.matching_customers == []
    assert result.total_outstanding == 0.0
