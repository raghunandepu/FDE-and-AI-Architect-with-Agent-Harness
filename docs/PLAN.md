# Plan: the claims pilot

Builds `docs/SPEC.md` on the skeleton in `docs/STATUS.md`, using `docs/TECH_STACK.md`. No code is written until you ask me to implement.

## What we are building

- **Backend**: FastAPI and SQLite. It loads UnderCover's records from `data/` at startup, serves them, records what the agent does, and enforces the payout rule.
- **Agent**: the UnderCover Agent, a LangChain `create_agent` that reads a claim through the backend's API, decides it and records the decision. It runs from the command line.
- **Dashboard**: the queue, the claim page with the decision and a live activity log, the agent's instructions, and a sign-off button for payouts over $1,000.
- **Tests**: pytest and vitest with a stub model, and Playwright end-to-end tests.

## Decisions to review

1. **Statuses.** Four, as the spec asks: `waiting`, `in_progress`, `awaiting_signoff`, `decided`. The `open` status in `data/claims.json` is loaded as `waiting`. An approved claim over $1,000 is `awaiting_signoff` until a handler signs off; every other decision is `decided`.
2. **The payout rule lives in the backend, not the prompt.** `pay` is a separate operation that takes the amount. It rejects (HTTP 409) any payment unless the claim is approved, the amount equals the decided payout, and, over $1,000, a handler has signed off. The agent can try to pay and the system still blocks it. Handler sign-off releases the payment (no real payments, so it is recorded only).
3. **Instructions and policy wording are served by the backend.** The agent loads its system prompt from `GET /api/instructions` and reads the wording via `GET /api/policy-wording`. The source is `backend/instructions.md`, shown read-only in the dashboard. Editing it later is a file change, not a code change.
4. **The agent sees only what it needs.** Its customer tool returns the customer's name and claim history, not their email, phone, address or date of birth.
5. **Activity log.** The agent reports each step (tool call, tool result, final reply) to the backend through a LangChain callback. The dashboard polls every 2 seconds, so a handler watches the agent work.
6. **Calculation by the model.** The agent works out payouts itself and records the calculation with its reason. No calculator tool in the pilot.
7. **Safe from the answer key.** Seeding reads named files only (`claims`, `policies`, `customers`, `plans`, `handlers`, `company`, `policy_wording.md`). A test fails if the backend or agent source mentions `evals`. I will not open `data/evals/` unless you ask.
8. **Out of scope**, per the spec: the claims manual, sign-in, real payments, messages to customers. `data/security/`, `knowledge.json` and `policy_wording_short.md` are not used.
9. **Dependencies.** The root `pyproject.toml` already has everything needed. The dashboard stays on plain React and `fetch`, with no router or UI library: two views switched by a state value or a hash.

## Phase 1: Backend data and read API

Build `backend/db.py` (SQLite schema, seeding from `data/`), models, and read routes. Database file `backend/undercover.db`, git-ignored, rebuilt from `data/` when missing. Tests use an in-memory database.

Routes (each with an `operation_id`, a one-line docstring, no optional inputs):

- `GET /api/claims` (queue in claim id order, with status)
- `GET /api/claims/{claim_id}`
- `GET /api/policies/{policy_id}` (with its plan's limits and add-ons)
- `GET /api/customers/{customer_id}/history`
- `GET /api/policy-wording`
- `GET /api/instructions`

Success criteria:

- [x] `uv run pytest -q backend` passes, with tests for seeding, each route and 404s
- [x] The queue has 25 claims, all `waiting`: `curl localhost:8000/api/claims` returns 25 items
- [x] `GET /api/claims/CLM-1001` returns the story, items and documents; `GET /api/policies/POL-2001` returns the premium plan limits
- [x] The history response contains no email, phone or address (asserted in a test)
- [x] `GET /api/policy-wording` matches `data/policy_wording.md`
- [x] Every route has an `operation_id` and a docstring (a test walks the OpenAPI schema)
- [x] A test fails if any file in `backend/` or `agent/` contains the text `evals`
- [x] `uv run ruff check`, `uv run ruff format --check` and `pyright` are clean

## Phase 2: Backend workflow and the payout rule

Write routes and the claim lifecycle:

- `POST /api/claims/{claim_id}/start`: `waiting` to `in_progress`
- `POST /api/claims/{claim_id}/events`: the agent's activity (kind and text)
- `POST /api/claims/{claim_id}/decision`: outcome (`approve`, `decline`, `refer`), payout, reason (2-3 sentences), policy section, calculation. A decision can be recorded only on an `in_progress` claim. A payout is required for approvals and must be 0 otherwise.
- `POST /api/claims/{claim_id}/pay`: takes the amount, as described in decision 2
- `POST /api/claims/{claim_id}/sign-off`: takes a `handler_id`, valid only when `awaiting_signoff`
- `GET /api/handlers`
- `POST /api/reset`: sets every claim back to `waiting` and clears decisions and events, for demos and tests

Success criteria:

- [x] `uv run pytest -q backend` passes, coverage at least 80%
- [x] Decision of approve at $420 leaves the claim `decided`; at $1,250 it leaves it `awaiting_signoff`
- [x] Paying a $1,250 claim before sign-off returns 409 and records nothing; after sign-off, paying succeeds
- [x] Paying the wrong amount, paying a declined or referred claim, or paying twice returns 409
- [x] Signing off with an unknown handler returns 404, and on a claim not awaiting sign-off returns 409
- [x] Decision on a `waiting` or already decided claim returns 409
- [x] Events come back in order on `GET /api/claims/{id}`
- [x] Walking the full flow with `curl` (start, event, decision, pay, sign-off) gives the expected statuses at each step

## Phase 3: The agent

Build `agent/main.py` on the skeleton's `run(claim_id, thread_id, llm)` entry point, and `agent/__main__.py`.

- Tools, each a thin call to the backend: `get_claim`, `get_policy`, `get_customer_history`, `get_policy_wording`, `record_decision`, `pay_claim`.
- System prompt from `GET /api/instructions`. The instructions in `backend/instructions.md` tell it to read the claim, policy, history and wording, decide per the wording, compute the payout (deductible, per-item and plan limits, waiting periods), record the decision with a 2-3 sentence reason citing the policy section, and pay only when the approved payout is $1,000 or less.
- `run` starts the claim, attaches a callback that posts each step as an event, and returns the final reply.
- `uv run -m agent` works every `waiting` claim in queue order. `uv run -m agent CLM-1001` works one claim. A failure on one claim is reported and the run continues with the next.

Success criteria:

- [ ] `uv run pytest -q agent` passes with a scripted stub model and no network
- [ ] A test of a full run on a small claim: the claim ends `decided`, with a decision, events and a payment
- [ ] A test where the stub approves $1,250 and tries to pay: the backend blocks it, the claim stays `awaiting_signoff`, and no payment is recorded
- [ ] A test that the customer tool never returns contact details
- [ ] `uv run -m agent --help`-style errors are clean: an unknown claim id prints a one-line error
- [ ] Optional live check, with your key and `MODEL_NAME` if you want a free model: `uv run -m agent CLM-1001` leaves a decision on the claim and the activity log shows each step. It costs a few cents and I will not compare against the answer key

## Phase 4: Dashboard

React, Vite and TypeScript strict, in `dashboard/src`. Instrument Sans, Instrument Serif and JetBrains Mono from Google Fonts. Brand colors from `docs/BRAND.md`, light and dark via `prefers-color-scheme`, rounded panels with no outlines, US dollars, plain business English.

- **Queue**: every claim with id, customer, type, amount claimed and a status badge (Sea Green, Marigold, Coral and Cerulean for the four states, with Midnight or white text as the brand says). A count per status above the list.
- **Claim page**: the customer's story, items and documents, the policy and plan, then the agent's decision (outcome, payout, reason, policy section, calculation), and the activity log, step by step, refreshing while the claim is `in_progress`. A **Sign off** button with a handler picker when `awaiting_signoff`.
- **Instructions**: the agent's instructions, read only.
- A typed API client in one module. No `any`.

Success criteria:

- [ ] `npm run check:ts` passes: Prettier, ESLint, `tsc` strict and vitest at 80% coverage
- [ ] Component tests with mocked fetch cover the queue, the claim page for each status, the sign-off action and the instructions page
- [ ] In the browser (Playwright MCP) against a running backend: the queue shows 25 claims; opening CLM-1001 shows its story and documents
- [ ] After running the agent on one claim (stubbed seed data from a test fixture, or live if you approve), the claim page shows the decision and the activity log
- [ ] A claim awaiting sign-off shows the Sign off button; signing off moves it to `decided` without a reload
- [ ] The instructions page shows the text and has no edit controls
- [ ] Screenshots in light and dark mode follow the brand: fonts, colors, no single-edge borders
- [ ] The browser console has no errors

## Phase 5: End-to-end tests, docs and final check

- `e2e/` Playwright tests: queue loads, claim opens, instructions read-only, and the sign-off flow. The tests seed state by calling the backend (decision and events through the API), so no model is called. Replace `health.spec.ts` with these.
- Update `docs/STATUS.md`: what is built, how to run it (`npm run dev`, `uv run -m agent`, `uv run -m agent CLM-1001`, `POST /api/reset`) and how to check it.
- Short `README.md` section, no emojis.
- Add `backend/undercover.db` to `.gitignore`.

Success criteria:

- [ ] `npm run e2e` passes on Windows
- [ ] `npm run check` passes in full (Python, TypeScript, Playwright) with no thresholds lowered and no rules disabled
- [ ] `docs/STATUS.md` lists every command and matches what is built
- [ ] `git status` is clean after the final commit; pre-commit hook passed on every commit; nothing pushed

## Process

Each phase: build with tests, check every criterion, tick it off here, update `docs/STATUS.md`, commit. No `--no-verify`.

## Questions for you

- Should sign-off be recorded as the handler's choice from a dropdown of the three handlers (my plan), or tied to a fixed handler since there is no sign-in?
- Do you want a "Run agent" button on the dashboard? The spec only asks for the command line, so I left it out.
