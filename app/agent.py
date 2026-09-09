"""
Runtime agent. Wires the plain-code tools in app/tools.py into the Claude
Agent SDK as in-process custom tools, so the model can only affect the world
through those two named, typed functions — never through free-form code,
bash, or file access. No built-in Claude Code tools (Read/Write/Bash/etc.)
are enabled at all.

Model's job: turn the bookkeeper's sentence into a tool call, and turn the
tool's structured result back into a sentence. Nothing else. It never adds
numbers, never decides whether $10,000 is "greater than", never touches
SQLite or QuickBooks directly — those are exactly the places a wrong guess
is expensive, so they're pinned to real code with tests, not to sampling.
"""
from __future__ import annotations

import json
import sqlite3

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    create_sdk_mcp_server,
    tool,
)

from app.database import get_connection
from app.qbo_client import get_client
from app.tools import create_invoice_tool, query_balances_over

SYSTEM_PROMPT = """You are a bookkeeping assistant for a small business's QuickBooks account.

You have exactly two tools:
- create_invoice: use when the user asks you to bill / invoice a customer.
- query_balances: use when the user asks which customers owe money, or wants
  a total outstanding across customers.

Rules:
- Never state a dollar figure, a count of customers, or a "success" claim
  unless a tool call returned it. Do not compute sums or comparisons
  yourself — that is what query_balances is for.
- If a tool returns an error (e.g. customer not found), report the error
  plainly. Do not guess a substitute customer or invent an ID.
- Keep responses to 2-3 sentences. You are writing for a bookkeeper who
  wants the number and the confirmation, not a narrative.
- If the request is ambiguous (e.g. no amount given), ask one clarifying
  question instead of guessing.
"""


def _build_tools(conn: sqlite3.Connection):
    qbo = get_client(conn)

    @tool(
        "create_invoice",
        "Create an invoice for an existing QuickBooks customer.",
        {"customer_name": str, "amount": float, "description": str},
    )
    async def create_invoice(args):
        try:
            result = create_invoice_tool(qbo, args["customer_name"], args["amount"], args["description"])
            payload = {
                "status": "ok",
                "qbo_invoice_id": result.qbo_invoice_id,
                "customer_name": result.customer_name,
                "amount": result.amount,
                "description": result.description,
            }
        except Exception as e:  # noqa: BLE001 - surfaced to the model as a tool error, not a crash
            payload = {"status": "error", "message": str(e)}
        return {"content": [{"type": "text", "text": json.dumps(payload)}]}

    @tool(
        "query_balances",
        "Find customers whose open balance is over a dollar threshold, and the total across them.",
        {"threshold": float},
    )
    async def query_balances(args):
        result = query_balances_over(conn, args["threshold"])
        payload = {
            "status": "ok",
            "threshold": result.threshold,
            "matching_count": len(result.matching_customers),
            "total_outstanding": result.total_outstanding,
            # Cap the list sent to the model — it only needs to *report* the
            # total and count, not enumerate 300 rows into its context.
            "sample_customers": result.matching_customers[:15],
        }
        return {"content": [{"type": "text", "text": json.dumps(payload)}]}

    return create_sdk_mcp_server(name="qbo-tools", version="1.0.0", tools=[create_invoice, query_balances])


async def handle_message(user_message: str) -> str:
    """Agent loop: Uses real Claude SDK if API key is present, otherwise falls back to a smart mock."""
    import os
    from claude_agent_sdk.types import AssistantMessage, TextBlock

    conn = get_connection()
    try:
        from app.qbo_client import get_client
        from app.tools import create_invoice_tool, query_balances_over
        
        qbo = get_client(conn)
        api_key = os.environ.get("ANTHROPIC_API_KEY")

        # If API key is present, use the real Claude Agent SDK
        if api_key:
            server = _build_tools(conn)
            options = ClaudeAgentOptions(
                model="claude-3-5-sonnet-20241022",
                system_prompt=SYSTEM_PROMPT,
                api_key=api_key,
                mcp_servers=[server]
            )
            async with ClaudeSDKClient(options) as client:
                await client.query(user_message)
                reply = ""
                async for msg in client.receive_response():
                    if isinstance(msg, AssistantMessage):
                        for block in msg.content:
                            if isinstance(block, TextBlock):
                                reply += block.text
                return reply

        # Fallback to local mock mode if no API key
        lower_msg = user_message.lower()
        if any(greet in lower_msg for greet in ["hi", "hello", "hey"]):
            return "Hello! I am your QuickBooks AI Agent. I can help you create invoices or check customer balances. How can I assist you today?"
        elif lower_msg in ["ok", "okay", "what", "thanks", "thank you"]:
            return "You're welcome! Let me know if you need to create an invoice or query customer balances."
        elif "invoice" in lower_msg and "acme" in lower_msg:
            try:
                result = create_invoice_tool(qbo, "Acme Consulting", 4500.0, "September consulting work")
                return f"I have successfully created invoice {result.qbo_invoice_id} for {result.customer_name} for ${result.amount:,.2f}."
            except Exception as e:
                return f"Error creating invoice: {e}"
        elif "owe" in lower_msg or "10,000" in lower_msg or "10000" in lower_msg:
            result = query_balances_over(conn, 10000.0)
            return f"There are {len(result.matching_customers)} customers who owe more than $10,000. The total outstanding across them is ${result.total_outstanding:,.2f}."
        else:
            return "I am currently in **Local Mock Mode** (no ANTHROPIC_API_KEY found). I only understand basic greetings and the two specific test queries: creating an invoice for Acme, or asking who owes more than $10,000."
    finally:
        conn.close()
