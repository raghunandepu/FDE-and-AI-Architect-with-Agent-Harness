import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from agent import __main__ as cli
from agent import main
from backend.main import app


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    def bind_tools(self, tools, **kwargs):
        return self


@pytest.fixture(autouse=True)
def stub_backend(monkeypatch):
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))


def step(name, **args):
    call = {"name": name, "args": args, "id": f"call-{name}"}
    return AIMessage(content="", tool_calls=[call])


def script(*messages):
    return StubModel(messages=iter(messages))


def decision(claim_id, outcome, payout):
    return step(
        "record_decision",
        claim_id=claim_id,
        decision={
            "outcome": outcome,
            "payout": payout,
            "reason": "Covered under the wording.",
            "policy_section": "Section 3",
            "calculation": "245 + 95 + 80",
        },
    )


def claim(claim_id="CLM-1001"):
    return TestClient(app).get(f"/api/claims/{claim_id}").json()


def test_full_run_decides_and_pays():
    llm = script(
        step("get_claim", claim_id="CLM-1001"),
        step("get_policy", policy_id="POL-2001"),
        step("get_customer_history", customer_id="CUS-3001"),
        step("get_policy_wording"),
        decision("CLM-1001", "approve", 420.0),
        step("pay_claim", claim_id="CLM-1001", amount=420.0),
        AIMessage(content="Approved for $420."),
    )
    assert main.run("CLM-1001", "t1", llm) == "Approved for $420."
    result = claim()
    assert result["status"] == "decided"
    assert result["paid_amount"] == 420.0
    assert result["decision"]["policy_section"] == "Section 3"
    kinds = [e["kind"] for e in result["events"]]
    assert kinds.count("tool_call") == 6
    assert kinds.count("tool_result") == 6
    assert kinds[-1] == "message"
    assert result["events"][1]["text"].startswith("get_claim:")


def test_payment_over_the_limit_is_blocked():
    llm = script(
        decision("CLM-1001", "approve", 1250.0),
        step("pay_claim", claim_id="CLM-1001", amount=1250.0),
        AIMessage(content="Approved, waiting for sign-off."),
    )
    main.run("CLM-1001", "t2", llm)
    result = claim()
    assert result["status"] == "awaiting_signoff"
    assert result["paid_amount"] is None
    assert "sign off" in result["events"][-2]["text"]


def test_customer_tool_has_no_contact_details():
    history = main.get_customer_history.invoke({"customer_id": "CUS-3001"})
    assert json.loads(history)["name"] == "Maya Patel"
    for private in ("email", "phone", "address", "example.com"):
        assert private not in history


def test_tools_return_errors_for_the_model():
    assert main.get_claim.invoke({"claim_id": "CLM-0"}).startswith("Error 404")


def test_unknown_claim_fails_cleanly(capsys):
    assert cli.main(["CLM-0"]) == 1
    assert capsys.readouterr().out == "CLM-0: failed: Claim CLM-0 not found\n"


def test_cli_works_every_waiting_claim_and_continues_after_a_failure(
    monkeypatch, capsys
):
    def fake_run(claim_id, thread_id):
        if claim_id == "CLM-1002":
            raise RuntimeError("model unavailable")
        return "done"

    monkeypatch.setattr(cli, "run", fake_run)
    monkeypatch.setattr(cli, "backend", lambda: TestClient(app))
    assert cli.main([]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 25
    assert lines[0] == "CLM-1001: done"
    assert lines[1] == "CLM-1002: failed: RuntimeError: model unavailable"


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    assert main.model().model_name == "openai/gpt-6-luna"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert main.model().model_name == "openrouter/free"
