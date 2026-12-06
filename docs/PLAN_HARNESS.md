# Plan: the harness

This plan builds `docs/HARNESS.md` on top of the pilot in six phases. Each phase leaves `npm run check` green and is committed before the next one starts.

When it's done, one run of the UnderCover Agent works the whole queue, or a capped part of it. A queue agent plans its work as a to-do list, which the queue page shows. It hands each claim to a fresh claim agent that looks up the sections of the wording and the manual it needs. Failures are put right by the code around the agent, so one bad claim never stops a run, strands a claim in progress or decides or pays it twice. DeepSeek V4.1 Flash is the default model.

## Design

### Two agents, one harness

The pilot's code organizes the work and the agent only decides. Now the agent organizes its own work, using pieces we build into our own agent. LangChain's `create_agent` and its built-in middleware are already in our stack (`langchain`), so no new framework is added. `deepagents` is installed in `pyproject.toml` but is not used.

| Agent | Job | Tools |
| --- | --- | --- |
| Queue agent | Plans the run, chooses the order, hands out claims, writes the summary | `list_claims`, `save_todos`, `work_claim`, `finish_run` |
| Claim agent | Works one claim from a clean start and reports in a line | `get_claim`, `get_policy`, `get_claim_history`, `search_documents`, `get_section`, `record_decision`, `pay_claim` |

- `work_claim(claim_id)` is the subagent. It builds a new claim agent with a new thread id and an empty history, runs it, and returns one line to the queue agent: `CLM-1001 approve $420.00`, or `CLM-1001 failed, back in the queue` or `CLM-1001 failed twice, left for a handler`. The claim agent's own messages never reach the queue agent, so the queue agent's context grows by one line per claim.
- Every step of the claim agent is recorded on its claim, as in the pilot. Nothing is recorded on a claim for the queue agent.
- `list_claims` gives the queue agent the waiting claims only, with id, type, summary, amount claimed and date, so it can choose an order without reading each claim.
- Tools are named after the backend operation they call. `work_claim` and `finish_run` are the exception because they run code, not one backend call.

### The claims manual, looked up

The backend splits `data/policy_wording.md` and `data/claims_manual.md` into their numbered `##` sections when it seeds, and stores them in a `sections` table (document, number, title, text). Three read operations serve them, and the agent reads nothing from disk:

| Operation | Route | What it does |
| --- | --- | --- |
| `list_sections` | `GET /api/documents/{document}/sections` | The numbers and titles of a document's sections. `document` is `wording` or `manual` |
| `search_documents` | `GET /api/documents/search/{query}` | Sections of either document that contain the query's words, best match first, with number, title and a short excerpt |
| `get_section` | `GET /api/documents/{document}/sections/{number}` | One section in full |

The claim agent's instructions no longer contain the wording. They say where to look: search the wording and the manual, and read the sections the claim needs. Whenever the claim agent reads a section, the agent code adds a `read` step (for example `Wording 3. Trip Delay`) so the claim page can list what was read. A `read` step is a new step kind.

### The run and its to-do list

A run is one start of the queue agent. New table `runs` (run id, started time, cap, summary, finished time) and `todos` (run id, position, text, status). New operations:

| Operation | Route | What it does |
| --- | --- | --- |
| `start_run` | `POST /api/runs` | Body `{cap}`. Starts a run and returns it |
| `save_todos` | `PUT /api/runs/{run_id}/todos` | Body `{items}`, each `{text, status}`. Replaces the run's to-do list |
| `finish_run` | `POST /api/runs/{run_id}/finish` | Body `{summary}`. Records the summary and the finish time |
| `get_latest_run` | `GET /api/runs/latest` | The most recent run with its to-do list and summary, or 404 when there has been none |

To-do status is `to_do`, `in_progress`, `done` or `left_for_handler`. `save_todos` is the queue agent's tool for planning and updating, so it replaces LangChain's `TodoListMiddleware`, whose statuses have no "left for a handler" and whose list lives outside the backend.

### The cap

The command line turns `--limit N` into the run's cap. A run with no limit has a cap equal to the number of waiting claims when it starts, so the cap is always a number (no optional inputs). The code counts the distinct claims `work_claim` has started in the run, and `work_claim` refuses a new claim once the count equals the cap. A retry of a claim already started doesn't count again. The queue agent is told the cap and how many it has used, and the rest of the claims stay waiting.

### Putting problems right

All of this is in code around the agents, not in the model's hands.

- **Timeouts and provider errors.** The model gets a request timeout and `max_retries`. The claim agent also gets LangChain's `ModelRetryMiddleware` and `ToolRetryMiddleware`, and `ModelCallLimitMiddleware` so a claim agent that loops is stopped and counts as a failure.
- **A failed claim.** New operation `fail_claim` (`POST /api/claims/{claim_id}/failure`, body `{error}`). It needs a claim in progress (409 otherwise). It adds one to the claim's `attempts` (a new column). On the first failure the claim goes back to `waiting`. On the second, it is decided as a referral with payout 0, the section "Not decided", and a reason saying the agent failed twice with the error, so a handler picks it up. That reuses the pilot's states and screens.
- **`work_claim` catches the failure.** It catches any exception from the claim agent, calls `fail_claim`, and returns the failure line. The queue agent can then call `work_claim` on the same claim again, and the run carries on whatever happens.
- **A failure after the decision.** If the claim is already decided when the error happens, `fail_claim` is not called. If the decision is an approval within the limit and it's unpaid, `work_claim` pays it with `pay_claim`, which the backend already refuses to repeat (409). A claim is never decided or paid twice because `record_decision` needs `in_progress` and `pay_claim` refuses a second payment.
- **A run that died.** When a run starts, the code calls `fail_claim` on every claim left `in_progress` by an earlier run, so a crash or Ctrl-C doesn't leave claims stuck.
- **The check for missed claims.** `finish_run` first counts claims still waiting and the slots left under the cap. If both are above zero it refuses and tells the queue agent which claims to work. Only when nothing is missed does it record the summary. If the queue agent stops without calling it, the code resumes it once with a message to finish. Otherwise the run is recorded as unfinished and the command exits with an error.

### Instructions

`backend/instructions.md` becomes two files, `backend/instructions/queue.md` and `backend/instructions/claim.md`, and `get_instructions` returns both as `{queue, claim}`. They are written from the policy wording and the manual only. `data/evals/` is not opened for them or for anything else in this plan. The queue instructions cover planning the to-do list, choosing an order, one `work_claim` per claim, retrying a claim that fails once, keeping the list current, the check before finishing and the short summary for the handlers. The claim instructions cover the steps of the pilot with the new lookups: read the claim, policy and history, search for the sections of the wording and the manual that apply, read them, then decide, record and pay. They carry over the three decisions, the payout rules and the sign-off rule. The manual's rules are the new part: a third claim in 12 months, losses to wild animals, meals without receipts and the manual's rules on missing documents and disagreements.

### The model

The default becomes `deepseek/deepseek-v4.1-flash` with `reasoning_effort="low"`. `MODEL_NAME` still overrides it, with no reasoning effort, as in the pilot.

### Command line

- `uv run -m agent` runs the queue agent on every waiting claim.
- `uv run -m agent --limit 5` caps the run at five claims.
- `uv run -m agent CLM-1001` works one claim with the claim agent alone. It has no queue agent and no to-do list, but it has the same failure handling.

### Dashboard

- The queue page gets an "Agent's plan" panel above the table: the latest run's to-do items, each with a status chip, and the summary when the run is finished. It refreshes every two seconds with the page. With no run, the panel says so.
- The claim page gets a "What the agent read" panel, from the `read` steps, and `read` steps show in the step list as a line.
- The instructions page shows the queue instructions and the claim instructions under their own headings.
- Status colors for to-do items follow `BRAND.md`: To do in Cerulean, In progress in Marigold, Done in Sea Green, Left for a handler in Coral.

### Stub model tests

Tests never call a model. The existing `StubModel` in `agent/tests/test_agent.py` replays scripted messages. Because the queue agent and each claim agent are separate agents, the tests give `work_claim` a factory for its claim model, so one stub can play the queue agent and others the claim agents. Provider errors are simulated by a stub that raises.

### How the criteria are checked

API calls run against `npm run dev` on a freshly seeded database (`uv run -m backend.seed`). Pages are checked in the browser with the Playwright MCP server at `http://localhost:5173`. Only the criteria marked "Live" use the real model. Each live run is preceded by a reseed and capped at five claims.

## Phase 1: The wording and the manual as sections

Split both documents into sections at seeding, add `list_sections`, `search_documents` and `get_section`, and add the `read` step kind.

- [x] `uv run -m backend.seed` still prints the counts and the database has sections for both documents: 12 for the wording and 14 for the manual
- [x] `curl -s localhost:8000/api/documents/manual/sections` lists 14 sections, starting with `1. Purpose and scope`
- [x] `curl -s localhost:8000/api/documents/wording/sections/3` returns the section titled `Trip Delay`, in full
- [x] `curl -s localhost:8000/api/documents/search/receipts` returns the manual's `10. Meals without receipts` section first
- [x] An unknown document or section number returns 404, and a query that matches nothing returns an empty list
- [x] `record_step` accepts the kind `read`
- [x] The OpenAPI test passes with the new operations, and `grep -rn evals backend agent dashboard/src` finds nothing
- [x] pytest covers each new operation, including the splitting of a document with a section that has no body
- [x] `npm run check` passes

## Phase 2: Runs, the to-do list and failed claims

Add the runs and todos tables, `start_run`, `save_todos`, `finish_run`, `get_latest_run`, the `attempts` column and `fail_claim`.

- [x] `curl -s localhost:8000/api/runs/latest` returns 404 on a fresh database
- [x] After `start_run` with cap 5, `get_latest_run` returns the run with cap 5, an empty to-do list and no summary
- [x] `save_todos` with three items stores them in order, and a second `save_todos` replaces them. A status outside the four returns 422, and an unknown run returns 404
- [x] `finish_run` stores the summary and the finish time, and a second call returns 409
- [x] `fail_claim` on an in-progress claim returns it `waiting` with attempts 1. After a second `start_claim` and `fail_claim`, the claim is `decided`, with a referral, payout 0, the section "Not decided" and a reason that names the error and says it failed twice
- [x] `fail_claim` on a waiting or decided claim returns 409
- [x] After `fail_claim`, `record_decision` on the claim returns 409 until it is started again, and `pay_claim` never records a second payment
- [x] `uv run -m backend.seed` resets runs, todos and attempts
- [x] The OpenAPI test passes with the new operations
- [x] `npm run check` passes

## Phase 3: The claim agent

Turn the pilot's agent into the claim agent: the new tools, the lookups, the retries and limits, the new default model, and `read` steps. Write `backend/instructions/claim.md`, and `get_instructions` returns `{queue, claim}` with a first draft of the queue file for now.

- [x] A pytest test checks the claim agent's tools are exactly `get_claim`, `get_policy`, `get_claim_history`, `search_documents`, `get_section`, `record_decision` and `pay_claim`, each named after a backend operation
- [x] A test checks that the claim agent's system prompt is the claim instructions from `get_instructions` and doesn't contain the text of any wording section
- [x] Stub model test: the stub searches the documents, reads a wording section and a manual section, decides and pays. The claim has `read` steps for both sections, in order, between its other steps
- [x] The pilot's stub tests (within the limit, over the limit, a decline, a referral) still pass with the new tools
- [x] Stub model test: a stub that raises on its second turn makes the claim agent fail, and `work_claim`'s failure handling returns the claim to `waiting`. A second failure leaves it decided as a referral for a handler
- [x] Stub model test: a stub that raises after the decision on an approval within the limit leaves the claim paid exactly once and not returned to the queue
- [x] A test checks that the default model is `deepseek/deepseek-v4.1-flash` with low reasoning effort, and that `MODEL_NAME` overrides it
- [x] Live, after a reseed: `uv run -m agent CLM-1001` prints the decision line, then the reason in two or three sentences. `curl -s localhost:8000/api/claims/CLM-1001/steps` shows calls to `search_documents` and `get_section` and `read` steps, and the claim is approved for 420.0 and paid
- [x] Live, after a reseed: a claim the manual changes, found by reading the claims and the manual, not `data/evals/`, is decided with a manual section in its steps (CLM-1019 on manual section 9 and CLM-1023 on manual section 5, in the phase 6 run)
- [x] `npm run check` passes

## Phase 4: The queue agent

Build the queue agent, `work_claim`, the cap, the check before finishing and the command line. Write `backend/instructions/queue.md`.

- [x] A pytest test checks the queue agent's tools are exactly `list_claims`, `save_todos`, `work_claim` and `finish_run`
- [x] Stub model test: a stub queue agent saves a to-do list, works three claims with stub claim agents and finishes. The three claims are decided, `get_latest_run` shows the to-do items and the summary, and the queue agent's messages hold one line per claim, not the claim agents' steps
- [x] Stub model test, the cap: with cap 2 and five waiting claims, the third `work_claim` is refused with a message, and three claims are still waiting after the run
- [x] Stub model test: a retry of a claim already started in the run doesn't use another slot of the cap
- [x] Stub model test, a failed claim doesn't stop the run: the first claim's agent raises, the other claims are decided, and the run finishes
- [x] Stub model test, a retry: a claim that failed once is tried again by the queue agent and decided, with attempts 1
- [x] Stub model test, failing twice: a claim whose agent raises both times is left as a referral for a handler, the to-do item is `left_for_handler`, and the run still finishes
- [x] Stub model test, the missed-claim check: `finish_run` is called with a claim waiting and slots left, and refuses naming the claim. After the claim is worked, `finish_run` succeeds
- [x] Stub model test: a queue agent that stops without finishing is resumed once, and a second early stop leaves the run unfinished and exits with an error
- [x] Stub model test: claims left `in_progress` by an earlier run go back in the queue when a new run starts
- [x] `uv run -m agent --limit 5` and `uv run -m agent CLM-1001` are parsed as described, with a test of the command line using stubs
- [x] Live, after a reseed: `uv run -m agent --limit 5` works exactly five claims and finishes with a summary. `curl -s localhost:8000/api/claims` shows five decided or waiting for sign-off, and twenty waiting
- [x] Live: `curl -s localhost:8000/api/runs/latest` shows a to-do list with every item `done` or `left_for_handler`, and the summary
- [x] `npm run check` passes

## Phase 5: The dashboard

Add the plan panel, the read panel and the two instruction sets.

- [x] vitest covers the plan panel with items in each status, the panel with no run, the summary shown on a finished run, the refresh, the read panel and the instructions page with both sets, against a stubbed `fetch`
- [x] e2e, to-do list: the test starts a run and saves a list through the API. Without a reload, the queue page shows each item with its status. After the test saves the list again with an item done, the page shows it as Done, again without a reload
- [x] e2e, read panel: the test starts a claim and records `read` steps. The claim page lists them under "What the agent read"
- [x] Browser, `/` with no run: the panel says there's no run yet
- [x] Browser, `/instructions`: both headings are shown with their text, and there is no text box, input or edit button
- [x] Browser, with `browser_evaluate`: each to-do status chip has the background color from the design
- [x] Browser: screenshots of the plan panel in light and dark mode show rounded panels with no outlines, no one-edge borders and no gradients
- [x] Browser: `browser_console_messages` shows no errors on any page, apart from the browser's log of the 404 for `/api/runs/latest` when there is no run
- [x] `npm run check` passes

## Phase 6: A live run, and the documents

Run the harness for real and bring the documents up to date.

- [x] Live, after `uv run -m backend.seed`: `uv run -m agent --limit 5` with the default model works five claims on its own, and `npm run dev` is running
- [x] Live, in the browser: snapshots during the run show the to-do list filling in and items moving from To do to In progress to Done, and the queue counts changing. Afterwards, each of the five claims shows its steps and a "What the agent read" panel, and twenty claims are still Waiting
- [x] Live: every decision has a section and a reason of two or three sentences. Every approval over $1,000 is waiting for sign-off with no payment. Every other approval is paid exactly its payout
- [x] `docs/SPEC.md` has the manual moved out of "Not for now", and says decisions follow the wording first and then the manual
- [x] `docs/TECH_STACK.md` describes the queue agent, the claim agent, the lookups, the new default model and `MODEL_NAME`
- [x] `docs/STATUS.md` describes what's built, the commands (`uv run -m agent`, `--limit 5`, `CLM-1001`), the new operations, and the results of the live run, without scoring it against `data/evals/`
- [x] This plan has every box ticked
- [x] `npm run check` passes

## Not in this plan

- Scoring the agent against the handlers' decisions in `data/evals/`, which the process says not to open unless asked.
- Starting a run from the dashboard. Runs start from the command line.
- Running claim agents in parallel. The queue agent works one claim at a time.
- A run history page. The queue page shows the latest run only.
- Sign-in, real payments and messages to customers, as `SPEC.md` says.
- Durable agent state, so a run that dies is restarted from its claims and not from where the model stopped.

## Questions for you

- **`attempts` and reseeding.** The new column and tables mean the existing `undercover.db` has to be reseeded with `uv run -m backend.seed`. Say if you'd rather the backend migrate it.
- **A claim that fails twice becomes a referral.** I chose this over a new state so the dashboard and sign-off rules stay as they are. Say if handlers should see it as a separate state instead.
