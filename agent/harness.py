"""The code around the agents: working one claim safely, however it goes."""

import json
import uuid
from typing import Any, Literal

from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ModelRetryMiddleware,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from agent import main
from agent.main import call_backend


def money(amount: float) -> str:
    """Format an amount like $1,250.00."""
    return f"${amount:,.2f}"


def settle(claim_id: str) -> str:
    """Pay a decided approval that is unpaid, and describe the claim in a line."""
    claim = call_backend("GET", f"/api/claims/{claim_id}")
    decision = claim["decision"]
    unpaid = claim["payment"] is None and claim["status"] == "decided"
    if decision["decision"] == "approve" and unpaid:
        call_backend(
            "POST", f"/api/claims/{claim_id}/payment", {"amount": decision["payout"]}
        )
    line = f"{claim_id} {decision['decision']} {money(decision['payout'])}"
    if claim["status"] == "waiting_for_sign_off":
        line += ", waiting for sign-off"
    return line


def work_claim(claim_id: str, llm: BaseChatModel | None = None) -> str:
    """Work one claim with a fresh claim agent and report in a line, never raising."""
    error = "The agent finished without a decision"
    try:
        main.run(claim_id, str(uuid.uuid4()), llm)
    except Exception as exc:  # a failed claim must not stop the run
        error = f"{type(exc).__name__}: {exc}"
    claim = call_backend("GET", f"/api/claims/{claim_id}")
    if claim["decision"] is not None:
        return settle(claim_id)
    if claim["status"] != "in_progress":
        return f"{claim_id} failed: {error}"
    failed = call_backend("POST", f"/api/claims/{claim_id}/failure", {"error": error})
    if failed["status"] == "waiting":
        return f"{claim_id} failed, back in the queue: {error}"
    return f"{claim_id} failed twice, left for a handler: {error}"


class TodoItem(BaseModel):
    text: str
    status: Literal["to_do", "in_progress", "done", "left_for_handler"]


def waiting_claims() -> list[dict[str, Any]]:
    """Return the waiting claims in the queue, in id order."""
    claims = call_backend("GET", "/api/claims")
    return [c for c in claims if c["status"] == "waiting"]


class QueueRun:
    """One run of the queue agent: its cap, the claims it has started and its tools."""

    def __init__(self, run_id: int, cap: int) -> None:
        self.run_id = run_id
        self.cap = cap
        self.started: set[str] = set()
        self.finished = False

    def due(self) -> list[str]:
        """Return the waiting claims the run must still work, within its cap."""
        waiting = [c["claim_id"] for c in waiting_claims()]
        retries = [c for c in waiting if c in self.started]
        fresh = [c for c in waiting if c not in self.started]
        return retries + fresh[: self.cap - len(self.started)]

    def tools(self) -> list[BaseTool]:
        """Build the queue agent's tools for this run."""

        @tool
        def list_claims() -> str:
            """List the waiting claims with their type, summary and amount claimed."""
            keys = ["claim_id", "claim_type", "summary", "amount_claimed"]
            claims = [{k: c[k] for k in keys} for c in waiting_claims()]
            return json.dumps(claims)

        @tool
        def save_todos(items: list[TodoItem]) -> str:
            """Save the run's to-do list, replacing the last one."""
            body = {"items": [item.model_dump() for item in items]}
            call_backend("PUT", f"/api/runs/{self.run_id}/todos", body)
            return "Saved"

        @tool("work_claim")
        def hand_out(claim_id: str) -> str:
            """Give one claim to a fresh claim agent, which reports in a line."""
            if claim_id not in {c["claim_id"] for c in waiting_claims()}:
                return f"{claim_id} is not waiting"
            if claim_id not in self.started and len(self.started) >= self.cap:
                return f"The cap of {self.cap} claims for this run is reached"
            self.started.add(claim_id)
            line = work_claim(claim_id)
            print(line, flush=True)
            return line

        @tool
        def finish_run(summary: str) -> str:
            """Finish the run with a summary, unless a claim was missed."""
            due = self.due()
            if due:
                return f"Not finished: still to work within the cap: {', '.join(due)}"
            call_backend(
                "POST", f"/api/runs/{self.run_id}/finish", {"summary": summary}
            )
            self.finished = True
            return "Run finished"

        return [list_claims, save_todos, hand_out, finish_run]


def release_stranded_claims() -> None:
    """Put back claims an earlier run left in progress."""
    for claim in call_backend("GET", "/api/claims"):
        if claim["status"] == "in_progress":
            error = {"error": "An earlier run stopped before this claim was decided"}
            call_backend("POST", f"/api/claims/{claim['claim_id']}/failure", error)


def work_queue(limit: int = 0, llm: BaseChatModel | None = None) -> None:
    """Run the queue agent on the waiting claims, capped at limit when it is above 0."""
    release_stranded_claims()
    waiting = len(waiting_claims())
    cap = min(limit, waiting) if limit else waiting
    run_id = call_backend("POST", "/api/runs", {"cap": cap})["run_id"]
    state = QueueRun(run_id, cap)
    instructions = call_backend("GET", "/api/instructions")["queue"]
    middleware: list[AgentMiddleware[Any, Any, Any]] = [
        ModelRetryMiddleware(
            max_retries=main.RETRIES, on_failure="error", initial_delay=main.RETRY_DELAY
        ),
        ModelCallLimitMiddleware(run_limit=20 * (cap + 2), exit_behavior="error"),
    ]
    agent = create_agent(
        llm or main.model(),
        tools=state.tools(),
        system_prompt=f"{instructions}\nThe cap for this run is {cap} claims.",
        middleware=middleware,
        checkpointer=InMemorySaver(),
    )
    config: RunnableConfig = {"configurable": {"thread_id": str(uuid.uuid4())}}
    message = "Run the queue."
    for _ in range(2):
        reply = agent.invoke(
            {"messages": [{"role": "user", "content": message}]}, config=config
        )
        if state.finished:
            print(call_backend("GET", "/api/runs/latest")["summary"])
            return
        message = "The run is not finished. Check the queue, then call finish_run."
        print(reply["messages"][-1].text, flush=True)
    raise RuntimeError(f"Run {run_id} did not finish")
