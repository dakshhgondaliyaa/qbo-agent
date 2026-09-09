"""
Plain Python business logic. These functions are wrapped as agent tools in
app/agent.py, but they are fully testable and usable on their own — pytest
calls them directly, without ever invoking the model. This is deliberate:
the two example requests in the brief both reduce to a lookup + either a
write or a sum, and none of that should depend on the model getting
arithmetic or a database write right.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from app.qbo_client import QBOClientBase, InvoiceResult


@dataclass
class BalanceQueryResult:
    threshold: float
    matching_customers: list[dict]
    total_outstanding: float


def create_invoice_tool(qbo: QBOClientBase, customer_name: str, amount: float, description: str) -> InvoiceResult:
    if amount <= 0:
        raise ValueError("Invoice amount must be positive")
    if not customer_name or not customer_name.strip():
        raise ValueError("customer_name is required")
    return qbo.create_invoice(customer_name.strip(), round(amount, 2), description.strip())


def query_balances_over(conn: sqlite3.Connection, threshold: float) -> BalanceQueryResult:
    rows = conn.execute(
        "SELECT customer_name, open_balance FROM customers "
        "WHERE open_balance > ? ORDER BY open_balance DESC",
        (threshold,),
    ).fetchall()
    matching = [{"customer_name": r["customer_name"], "open_balance": r["open_balance"]} for r in rows]
    total = round(sum(r["open_balance"] for r in rows), 2)
    return BalanceQueryResult(threshold=threshold, matching_customers=matching, total_outstanding=total)
