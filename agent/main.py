"""The UnderCover Agent."""

import os
from typing import Any, Literal

import httpx
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, SecretStr

load_dotenv(override=True)

BACKEND_URL = "http://localhost:8000"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openai/gpt-6-luna"
LOG_LIMIT = 800


def backend() -> httpx.Client:
    """Return a client for the UnderCover backend."""
    return httpx.Client(base_url=BACKEND_URL, timeout=30)


def call(method: str, path: str, body: dict[str, Any] | None = None) -> str:
    """Call the backend and return the reply, or the error for the model to read."""
    with backend() as client:
        response = client.request(method, path, json=body)
    if response.is_error:
        return f"Error {response.status_code}: {response.json()['detail']}"
    return response.text


@tool
def get_claim(claim_id: str) -> str:
    """Get a claim: the customer's story, the items claimed and the documents."""
    return call("GET", f"/api/claims/{claim_id}")


@tool
def get_policy(policy_id: str) -> str:
    """Get a policy: the plan, its limits, the add-ons, the trip and the travelers."""
    return call("GET", f"/api/policies/{policy_id}")


@tool
def get_customer_history(customer_id: str) -> str:
    """Get a customer's name and their earlier claims."""
    return call("GET", f"/api/customers/{customer_id}/history")


@tool
def get_policy_wording() -> str:
    """Get the policy wording, the contract that decisions follow."""
    return call("GET", "/api/policy-wording")


class Decision(BaseModel):
    """The agent's decision on a claim."""

    outcome: Literal["approve", "decline", "refer"]
    payout: float
    reason: str
    policy_section: str
    calculation: str


@tool
def record_decision(claim_id: str, decision: Decision) -> str:
    """Record the decision on a claim. The payout is 0 unless the outcome is approve."""
    return call("POST", f"/api/claims/{claim_id}/decision", decision.model_dump())


@tool
def pay_claim(claim_id: str, amount: float) -> str:
    """Pay an approved claim its payout, which must be $1,000 or less."""
    return call("POST", f"/api/claims/{claim_id}/pay", {"amount": amount})


TOOLS = [
    get_claim,
    get_policy,
    get_customer_history,
    get_policy_wording,
    record_decision,
    pay_claim,
]


class ActivityLog(BaseCallbackHandler):
    """Reports each tool call and result to the backend as the claim's activity."""

    def __init__(self, claim_id: str) -> None:
        self.claim_id = claim_id

    def post(self, kind: str, text: str) -> None:
        """Send one step to the backend."""
        if len(text) > LOG_LIMIT:
            text = text[:LOG_LIMIT] + "..."
        call(
            "POST", f"/api/claims/{self.claim_id}/events", {"kind": kind, "text": text}
        )

    def on_tool_start(
        self, serialized: dict[str, Any] | None, input_str: str, **kwargs: Any
    ) -> None:
        name = (serialized or {}).get("name", "tool")
        self.post("tool_call", f"{name}: {input_str}")

    def on_tool_end(self, output: Any, **kwargs: Any) -> None:
        self.post("tool_result", str(getattr(output, "content", output)))


def model() -> ChatOpenAI:
    """Return the model named in MODEL_NAME, or GPT-6 Luna by default."""
    name = os.getenv("MODEL_NAME")
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if name else "low",
    )


def run(claim_id: str, thread_id: str, llm: BaseChatModel | None = None) -> str:
    """Run the agent on one claim and return its final reply."""
    with backend() as client:
        client.post(f"/api/claims/{claim_id}/start").raise_for_status()
        instructions = client.get("/api/instructions").json()["text"]
    log = ActivityLog(claim_id)
    agent = create_agent(llm or model(), tools=TOOLS, system_prompt=instructions)
    result = agent.invoke(
        {"messages": [{"role": "user", "content": f"Work claim {claim_id}."}]},
        config={"configurable": {"thread_id": thread_id}, "callbacks": [log]},
    )
    reply = result["messages"][-1].text
    log.post("message", reply)
    return reply
