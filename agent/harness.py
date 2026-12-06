"""The code around the agents: working one claim safely, however it goes."""

import uuid

from langchain_core.language_models import BaseChatModel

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
