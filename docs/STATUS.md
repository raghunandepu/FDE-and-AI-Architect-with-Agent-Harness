# Status

The claims pilot, built phase by phase from `docs/PLAN.md`.

## Built

- `backend/`: FastAPI and SQLite, seeded from `data/` into `backend/undercover.db` (git-ignored, recreated when missing). Read routes for claims, policies, customer history, handlers, the policy wording and the agent's instructions (`backend/instructions.md`). Workflow routes: start, events, decision, pay and sign-off, with the payout rule enforced (409 on a payment over $1,000 before sign-off), and `POST /api/reset` to put every claim back to waiting.
- `agent/`: the skeleton entry point `run(claim_id, thread_id)`.
- `dashboard/`: the skeleton page.
- `e2e/`: the skeleton test.

## Commands

- `npm run dev`: backend on port 8000, dashboard on port 5173
- `npm run check`: every check
