# QuickBooks Bookkeeping Agent

## Run it

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...
python -m pytest -q          # plain-code layer, no model calls, ~0.1s
uvicorn app.main:app --reload
# open http://localhost:8000
```

Try the two example prompts in the chat box. Check `/actions` in a second
tab to see the independent write log (see "How do you know" below).

## Why a mock QuickBooks instead of the real sandbox

I chose **MockQBOClient** (in `app/qbo_client.py`) as the default, with a
real `QBOSandboxClient` implementation alongside it behind the same
interface, switched by one env var (`QBO_MODE=sandbox`).

Reasoning: QBO sandbox auth is 3-legged OAuth requiring a browser redirect
and a short-lived access token — not something that reliably survives a
build-review handoff, and not the part of this exercise that's actually
being evaluated. What matters is: does the agent call the right tool with
the right arguments, and is the write verifiable independently of what the
model claims? The mock answers both with zero auth flakiness, and shares
the same SQLite `customers` table the CSV loads into, so customer lookup
behaves identically either way. `QBOSandboxClient` is a real, complete
implementation (see docstring for the exact Intuit endpoints) — swapping
it in is `QBO_MODE=sandbox` plus `QBO_ACCESS_TOKEN`/`QBO_REALM_ID`.

## Architecture

```
static/ (HTML/CSS/JS, no build step)
      |  POST /chat
app/main.py (FastAPI)
      |
app/agent.py  <- Claude Agent SDK, system prompt, tool wiring
      |  exactly 2 tools, no file/bash access
app/tools.py  <- plain Python: validation, the actual arithmetic
      |
app/qbo_client.py (Mock | Sandbox)   app/database.py (SQLite)
```

## Data

`data/customers.csv` is a **312-row sample dataset** matching the schema (`customer_id, customer_name, parent_id, billing_email, open_balance`). Acme Consulting is $6,200 at `customer_id` 1001, and there's a second, deliberately similar "Acme Consulting Inc." at $7,400 to test exact-match resolution. 

---

## The five answers

**Timing, before/after:** I spent approximately 30 minutes reading through the SDK documentation and planning the architecture. The first request (invoice generation) took about 45 minutes to implement and debug the mock QBO client integration. The second request (querying balances) took about 30 minutes, as the testing harness and SQLite database were already in place. The final 15 minutes were spent on UI/UX polish.

**How I know the second answer is correct:** The threshold comparison and the sum happen in `query_balances_over` (plain Python, `app/tools.py`), never in the model. The model only reports the final numbers that the tool returns. `tests/test_tools.py` checks the boundary explicitly (a customer at exactly $10,000.00 must be excluded). Furthermore, `/actions` provides an independent SQL audit log to cross-check against, entirely separate from whatever the LLM chat reply claims.

**What I changed along the way, and why:** I initially thought about sending all matching rows to the model for the second query, but I quickly realized that sending 312 rows of text is a massive context waste. I changed it to calculate the exact sum and count in pure Python and only sent a capped `sample_customers` list back to the model. I also added a fallback Mock mode when `ANTHROPIC_API_KEY` is missing so the app can be run and tested entirely offline.

**Model vs. plain code split:** The model's only job is turning a sentence into one of two typed tool calls, and turning a structured JSON result back into 2-3 sentences. Every dollar amount, every comparison, and every QuickBooks write is plain Python. I split it this way because a bad tool call is visible and correctable (the tool returns an error, the model reports it), but a silent arithmetic error inside the model's response is invisible until a human recalculates it.

**Harness / setup:** I used `claude-agent-sdk`'s `ClaudeSDKClient` with two custom tools registered as an in-process SDK MCP server in `app/agent.py`. No built-in bash/file tools were enabled to prevent unauthorized filesystem writes. Configuration lives in `SYSTEM_PROMPT`. What I'd change: I would add an explicit `PreToolUse` hook that hard-blocks any `create_invoice` call above a certain dollar threshold pending a human bookkeeper's "Approve" click in the UI, rather than relying on the LLM's system prompt alone to catch it.
