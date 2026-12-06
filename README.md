# AI Customer-Support Agent with Tool Use

> **Demo project for a fictional business.** "Harbor & Pine" is not a real store; all customers, orders and tracking numbers are made up (example.com addresses).

An agent that reads an incoming customer message (email or chat), decides which tools to call, and either drafts a reply or takes a safe action. Anything risky, and any reply the agent is unsure about, waits in a human approval inbox. Every step (tool calls, inputs, outputs, guardrail decisions) is stored and shown as a trace.

![Inbox with a return waiting for approval](docs/screenshots/desktop-inbox.png)

## What it does

- **Agent loop** with a hard step cap. The model proposes tool calls, the server validates and runs them, results go back to the model, until it writes a reply or escalates.
- **Tools** (all arguments validated, unknown fields rejected):
  - `lookup_order(order_id | email)`: items, status, tracking, return eligibility. A customer only ever sees their own orders.
  - `check_shipping_status(tracking)`: carrier status, last scan, ETA.
  - `search_policy(question)`: keyword search over a small policy knowledge base.
  - `create_return_request(order, items, reason)`: validates the order, items and 30-day window, then files an approval. **Nothing happens until a person approves.**
  - `escalate_to_human(reason)`: hands the conversation over.
  - `draft_reply(body, confidence)`: the final step. At or above the confidence threshold (0.7) the reply is sent; below it, it waits for review.
- **Human in the loop**: inbox with filters, conversation view, approve/reject buttons for pending actions. Approval re-validates the request at execution time.
- **Guardrails**: argument validation, max steps (then escalate), prompt-injection screening that restricts the toolset, no refund tool at all, order data scoped to the sender, emails masked in the stored trace, logs carry ids and tool names only.
- **Swappable LLM**: `ScriptedMockProvider` (default, offline, deterministic) and an Anthropic provider using the Messages API tool-use format.

## Architecture

```mermaid
flowchart LR
    C[Customer message<br/>email or chat] --> API[FastAPI]
    API --> G{Injection<br/>screen}
    G -->|clean| A[Agent loop<br/>max 6 steps]
    G -->|suspicious| R[Restricted tools<br/>search, escalate, reply]
    R --> A
    A <-->|tool_use / tool_result| L[LLM provider<br/>mock or Anthropic]
    A --> T[Validated tools<br/>orders, shipping, policy]
    T --> DB[(SQLite)]
    A -->|high confidence reply| S[Sent to customer]
    A -->|return request or low confidence| Q[Approval queue]
    A -->|anger, legal, injection, error| E[Escalated to human]
    Q --> H[Inbox UI:<br/>approve / reject]
    H -->|approve| X[Execute + confirm to customer]
    A --> TR[Trace of every step]
    TR --> UI[Conversation view]
```

## Screenshots

| Trace of a "where is my order" run | Return waiting for approval |
|---|---|
| ![Trace](docs/screenshots/desktop-trace.png) | ![Pending approval](docs/screenshots/desktop-approval-pending.png) |

| After approval | Injection attempt escalated |
|---|---|
| ![Approved](docs/screenshots/desktop-approval-approved.png) | ![Injection](docs/screenshots/desktop-injection-escalated.png) |

Mobile (390 px):

<img src="docs/screenshots/mobile-inbox.png" width="260"> <img src="docs/screenshots/mobile-approval.png" width="260">

## Run it

Requires Python 3.11+ (developed on 3.14).

```bash
python -m venv .venv
.venv/Scripts/activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:get_app --factory --port 8000
```

Open http://127.0.0.1:8000. The first start creates `data/demo.db` and a small demo inbox. Use **New message** to send your own (sample buttons: order status, return, policy question, injection attempt).

No API key is needed: the default provider is the offline mock.

### Using the Anthropic provider

```bash
export LLM_PROVIDER=anthropic
export ANTHROPIC_API_KEY=...        # your own key, from your shell, never from a file in the repo
export ANTHROPIC_MODEL=claude-sonnet-5-5   # default, configurable
```

The provider is wired to the Messages API tool-use format (`tools`, `tool_use` and `tool_result` blocks) and its request/response handling is covered by tests against a mocked HTTP transport. **It has not been run against the live API in this demo; please verify it with your own key.**

### Configuration

| Variable | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `mock` | `mock` or `anthropic` |
| `ANTHROPIC_MODEL` | `claude-sonnet-5-5` | model id for the Anthropic provider |
| `MAX_STEPS` | `6` | model turns before the agent stops and escalates |
| `CONFIDENCE_THRESHOLD` | `0.7` | replies below this wait for approval |
| `DEMO_DB` | `data/demo.db` | SQLite path |

## Tests

```bash
python -m pytest                      # 28 unit/integration tests
cd e2e && npm install && npx playwright install chromium && npx playwright test   # 2 browser tests, 1 worker
```

Last run: **28 passed** (pytest) and **2 passed** (Playwright). Covered: intent routing, each tool and its validation, ownership checks, the approval gate (a return creates nothing until approved, a decision cannot be repeated), max-step stop, provider failure, invalid tool arguments returned to the model, trace email masking, the Anthropic request format, prompt injection (a message telling the agent to refund everything triggers no action; even a model that obeys it is refused because the tool is not offered and is blocked at execution), and escalation. End to end: "where is my order" is answered with the tracking status, and a return request waits for approval and is then approved.

Screenshots are generated by `e2e/screenshots.mjs`.

## Honest scope

- The mock provider is rule-based; it demonstrates the loop, guardrails and UI, not language quality. Real answer quality depends on the model and prompt you plug in.
- Sending "email" is simulated (replies are stored in the conversation); there is no mail or payment integration.
- Injection screening is a pattern list plus structural limits (restricted tools, mandatory approval). It reduces risk; it is not a complete defence, which is why risky actions always need a human.
- Authentication, multi-user roles and rate limiting are out of scope for this demo.

## Project layout

```
app/            FastAPI app, agent loop, tools, policies, providers/, static UI
tests/          pytest suite
e2e/            Playwright tests and screenshot script
docs/screenshots/
```

## License

MIT. Author: Hoang Buu.
