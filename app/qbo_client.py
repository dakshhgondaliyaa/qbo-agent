"""
QuickBooks client — plain code. Two implementations behind one interface so
the rest of the app (and the agent's tools) never know which one is active.

Why a mock exists at all: this build environment has no outbound network
route to Intuit's API domains, and QBO sandbox auth is a 3-legged OAuth flow
that needs a browser redirect — not something you can stand up unattended in
two hours. MockQBOClient mirrors the real request/response shape closely
enough that swapping QBOSandboxClient in later is a one-line change (see
README "Why I chose a mock, and how to switch to the real sandbox").

Real QBO docs used for the request shape below:
  https://developer.intuit.com/app/developer/qbo/docs/api/accounting/most-commonly-used/invoice
  https://developer.intuit.com/app/developer/qbo/docs/api/accounting/most-commonly-used/customer
"""
from __future__ import annotations

import os
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

import requests


@dataclass
class InvoiceResult:
    qbo_invoice_id: str
    customer_name: str
    amount: float
    description: str
    doc_number: Optional[str] = None


class QBOClientBase(ABC):
    @abstractmethod
    def find_customer(self, name: str) -> Optional[dict]:
        """Look up a customer by name. Returns None if not found."""

    @abstractmethod
    def create_invoice(self, customer_name: str, amount: float, description: str) -> InvoiceResult:
        """Create an invoice for an existing customer. Raises if customer not found."""


class MockQBOClient(QBOClientBase):
    """
    In-memory stand-in for the QuickBooks sandbox. Backed by the same SQLite
    `customers` table the CSV was loaded into, so customer lookups behave
    identically to hitting the real Customer.Query endpoint — only the
    invoice-creation side effect is faked (assigns a fake QBO id, logs to
    the `actions` table instead of POSTing to Intuit).
    """

    def __init__(self, conn):
        self.conn = conn

    def find_customer(self, name: str) -> Optional[dict]:
        row = self.conn.execute(
            "SELECT * FROM customers WHERE customer_name = ? COLLATE NOCASE", (name,)
        ).fetchone()
        return dict(row) if row else None

    def create_invoice(self, customer_name: str, amount: float, description: str) -> InvoiceResult:
        customer = self.find_customer(customer_name)
        if not customer:
            raise ValueError(f"No customer found matching '{customer_name}'")

        fake_qbo_id = f"MOCK-INV-{uuid.uuid4().hex[:8].upper()}"

        self.conn.execute(
            "UPDATE customers SET open_balance = open_balance + ? WHERE customer_id = ?",
            (amount, customer["customer_id"]),
        )
        self.conn.execute(
            "INSERT INTO actions (action_type, customer_name, amount, description, qbo_invoice_id, raw_request) "
            "VALUES ('create_invoice', ?, ?, ?, ?, ?)",
            (customer_name, amount, description, fake_qbo_id, f"{customer_name}|{amount}|{description}"),
        )
        self.conn.commit()

        return InvoiceResult(
            qbo_invoice_id=fake_qbo_id,
            customer_name=customer_name,
            amount=amount,
            description=description,
            doc_number=fake_qbo_id,
        )


class QBOSandboxClient(QBOClientBase):
    """
    Real Intuit sandbox client. Needs env vars:
      QBO_ACCESS_TOKEN, QBO_REALM_ID
    (get these by running the OAuth playground flow once:
     https://developer.intuit.com/app/developer/playground)

    NOT exercised by the automated tests or the demo run in this
    environment — no network path to Intuit's API from this sandbox, and a
    fresh access token expires in ~1hr, which doesn't survive a take-home
    review cycle. Included so the swap from Mock is a real, working
    implementation rather than a stub. See README for how to point the app
    at this class instead of MockQBOClient.
    """

    BASE_URL = "https://sandbox-quickbooks.api.intuit.com/v3/company"

    def __init__(self):
        self.access_token = os.environ["QBO_ACCESS_TOKEN"]
        self.realm_id = os.environ["QBO_REALM_ID"]
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {self.access_token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            }
        )

    def find_customer(self, name: str) -> Optional[dict]:
        query = f"select * from Customer where DisplayName = '{name}'"
        resp = self.session.get(
            f"{self.BASE_URL}/{self.realm_id}/query",
            params={"query": query, "minorversion": "70"},
        )
        resp.raise_for_status()
        customers = resp.json().get("QueryResponse", {}).get("Customer", [])
        return customers[0] if customers else None

    def create_invoice(self, customer_name: str, amount: float, description: str) -> InvoiceResult:
        customer = self.find_customer(customer_name)
        if not customer:
            raise ValueError(f"No customer found matching '{customer_name}' in QBO sandbox")

        payload = {
            "CustomerRef": {"value": customer["Id"]},
            "Line": [
                {
                    "Amount": amount,
                    "DetailType": "SalesItemLineDetail",
                    "Description": description,
                    "SalesItemLineDetail": {
                        # Sandbox company file ships with a default "Services" item (Id "1").
                        # Replace with a real ItemRef for a non-sandbox company.
                        "ItemRef": {"value": "1", "name": "Services"}
                    },
                }
            ],
        }
        resp = self.session.post(
            f"{self.BASE_URL}/{self.realm_id}/invoice",
            params={"minorversion": "70"},
            json=payload,
        )
        resp.raise_for_status()
        inv = resp.json()["Invoice"]
        return InvoiceResult(
            qbo_invoice_id=inv["Id"],
            customer_name=customer_name,
            amount=amount,
            description=description,
            doc_number=inv.get("DocNumber"),
        )


def get_client(conn) -> QBOClientBase:
    """Single switch point: env var flips Mock <-> real sandbox."""
    if os.environ.get("QBO_MODE") == "sandbox":
        return QBOSandboxClient()
    return MockQBOClient(conn)
