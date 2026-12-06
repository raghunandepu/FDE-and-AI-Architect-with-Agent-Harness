# Tech stack

- `backend/`: FastAPI and SQLite. It holds the policy wording and the claims manual as numbered sections, and the runs and their to-do lists. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Paying a claim is a separate operation that takes the amount.
- `agent/`: LangChain's `create_agent` on OpenRouter, in two agents with no other agent framework. The queue agent plans the run as a to-do list and hands each claim to a claim agent, a fresh subagent for each claim. The claim agent looks up the sections of the policy wording and the claims manual it needs. LangChain's retry and call-limit middleware guard each agent, and the code around them puts failures right. Both reach claims, documents and their instructions only through the backend's API. They use `deepseek/deepseek-v4.1-flash` with low reasoning effort by default, or the model in the environment variable `MODEL_NAME` if set, such as `openrouter/free`.
- `dashboard/`: React, Vite and TypeScript.
- `e2e/`: Playwright tests.
- `data/`: the business data the backend starts from. The agent never sees `data/evals/`, which holds the answer key.

Python 3.12 with uv, all in the root `pyproject.toml`. Node 26. The OpenRouter key is `OPENROUTER_API_KEY` in `.env`.
