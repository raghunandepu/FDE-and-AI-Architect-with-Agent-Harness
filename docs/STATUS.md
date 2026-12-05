# Status

The claims pilot, built phase by phase from `docs/PLAN.md`.

## Built

- `backend/`: FastAPI and SQLite, seeded from `data/` into `backend/undercover.db` (git-ignored, recreated when missing). Read routes for claims, policies, customer history, handlers, the policy wording and the agent's instructions (`backend/instructions.md`). Workflow routes: start, events, decision, pay and sign-off, with the payout rule enforced (409 on a payment over $1,000 before sign-off), and `POST /api/reset` to put every claim back to waiting.
- `agent/`: `run(claim_id, thread_id)` reads its instructions from the backend, works the claim with six tools (claim, policy, customer history, policy wording, record decision, pay) and posts each step to the backend as activity. It never touches `data/evals/`.
- `dashboard/`: the queue with a count per status, the claim page (story, items, documents, policy, decision, live activity log, sign-off for payouts over $1,000) and the read-only agent instructions. Plain React with hash links, polling every 2 to 3 seconds.
- `e2e/`: the skeleton test.

## Commands

- `npm run dev`: backend on port 8000, dashboard on port 5173
- `uv run -m agent`: the agent works every waiting claim in queue order
- `uv run -m agent CLM-1001`: the agent works one claim
- `npm run check`: every check
