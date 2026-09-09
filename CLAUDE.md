# CLAUDE.md — build-time agent config

This file configures Claude Code / the coding agent while *building* this
repo. It is separate from `app/agent.py`, which is the system prompt for the
runtime QuickBooks agent that ships as the product.

## Stack (fixed, do not deviate)
- Python 3.12, FastAPI, SQLite (stdlib `sqlite3`), pytest
- Plain HTML/CSS/JS in `static/` — no React, no build step, no bundler
- `claude-agent-sdk` for the runtime agent loop
- No ORM. No new dependencies beyond `requirements.txt` without asking first.

## Non-negotiable design rule
**The model never does arithmetic, never writes directly to the database, and
never talks to the QuickBooks API.** Every model turn ends in exactly one
tool call. Tools are plain, deterministic Python. Summing balances, filtering
by threshold, formatting currency, and writing invoice records are all code
paths the model cannot see or influence — it only sees their output. If a
task starts to require the model to "just compute" something, stop and move
that logic into a tool instead of trusting the model to get it right.

## What "done" looks like for this task
1. `python -m pytest` passes with tools tested directly (no live model calls
   in tests — those are slow, flaky, and not what we're verifying).
2. `uvicorn app.main:app` serves a chat UI at `/` that handles both example
   prompts correctly.
3. Every write to QuickBooks (real sandbox or mock) is logged to
   `data/agent.db` in an `actions` table before it's reported back to the
   user, so every claimed action is independently checkable.

## Working style for this session
- Small commits. After each tool (`create_invoice`, `query_balances`) works
  standalone under pytest, THEN wire it into the agent — don't build the
  agent loop and the business logic at the same time.
- Prefer editing over rewriting once a file exists.
- Do not invent QuickBooks API fields you haven't confirmed — check
  `app/qbo_client.py`'s docstring links before guessing at the Invoice or
  Customer schema.
- Flag anywhere you're uncertain rather than filling the gap silently.
