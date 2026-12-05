# Status

The claims pilot is built, from `docs/PLAN.md`.

## What is built

- `backend/`: FastAPI and SQLite, seeded from `data/` into `backend/undercover.db` (git-ignored, recreated when missing). Read routes for claims, policies, customer history, handlers, the policy wording and the agent's instructions (`backend/instructions.md`). Workflow routes: start, events, decision, pay and sign-off. The payout rule is enforced here: paying an approved claim over $1,000 returns 409 until a handler signs off, and sign-off releases the payment. No real payments are made.
- `agent/`: `run(claim_id, thread_id)` loads its instructions from the backend, works the claim with six tools (claim, policy, customer history, policy wording, record decision, pay) and posts each step to the backend as the claim's activity. It reaches data only through the backend API and never touches `data/evals/`. Its customer tool returns the name and claim history only.
- `dashboard/`: the queue with a count per status, the claim page (story, items, documents, policy, decision, live activity log, sign-off for payouts over $1,000) and the read-only agent instructions. Plain React with hash links, polling every 2 to 3 seconds.
- `e2e/`: Playwright tests of the queue, a claim, the instructions and the sign-off flow. They set up state through the backend API and call no model.

## Commands

- `uv sync` and `npm install`: install everything
- `npm run dev`: backend on port 8000, dashboard on port 5173
- `uv run -m agent`: the agent works every waiting claim in queue order
- `uv run -m agent CLM-1001`: the agent works one claim
- `curl -X POST localhost:8000/api/reset`: put every claim back to waiting and clear decisions and activity
- `npm run check`: Python, TypeScript and Playwright checks

## Notes

- The agent needs `OPENROUTER_API_KEY` in `.env`, and uses `MODEL_NAME` if set.
- The end-to-end tests reset the claims in the database the running backend uses.
- Not built, as the spec says: the claims manual, sign-in, real payments, messages to customers.
