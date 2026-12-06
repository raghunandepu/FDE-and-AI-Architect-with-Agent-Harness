import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage

from agent import __main__ as cli
from agent import harness, main
from agent.tools import TOOLS


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies and keeps the prompts it was sent."""

    prompts: list[list[BaseMessage]] = []

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.prompts.append(messages)
        return super()._generate(messages, stop, run_manager, **kwargs)


def call(name, text="", **args):
    return AIMessage(
        content=text, tool_calls=[{"name": name, "args": args, "id": f"call-{name}"}]
    )


def script(claim_id, policy_id, customer_id, decision, payout, *extra):
    return StubModel(
        messages=iter(
            [
                call("get_claim", claim_id=claim_id),
                call("get_policy", policy_id=policy_id),
                call("get_claim_history", customer_id=customer_id),
                call(
                    "record_decision",
                    claim_id=claim_id,
                    decision=decision,
                    payout=payout,
                    section="Section 3, Trip Delay",
                    reason="The delay was covered.",
                ),
                *extra,
                AIMessage(content=f"Decision: {decision}."),
            ]
        )
    )


def test_tools_are_named_after_backend_operations(client):
    operations = {
        operation["operationId"]
        for path in client.get("/openapi.json").json()["paths"].values()
        for operation in path.values()
    }
    names = [t.name for t in TOOLS]
    assert names == [
        "get_claim",
        "get_policy",
        "get_claim_history",
        "search_documents",
        "get_section",
        "record_decision",
        "pay_claim",
    ]
    assert set(names) <= operations


def test_get_instructions(client):
    instructions = client.get("/api/instructions").json()
    assert instructions["queue"].startswith("# Queue agent")
    assert instructions["claim"].startswith("# Claim agent")
    assert "## 10. How we work out your payment" not in instructions["claim"]


def test_run_approves_and_pays_within_the_limit(client):
    stub = script(
        "CLM-1001",
        "POL-2001",
        "CUS-3001",
        "approve",
        420.0,
        call("pay_claim", text="Paying now.", claim_id="CLM-1001", amount=420.0),
    )
    assert main.run("CLM-1001", "thread-1", stub) == "Decision: approve."

    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["thread_id"] == "thread-1"
    assert claim["decision"]["payout"] == 420.0
    assert claim["payment"]["amount"] == 420.0

    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert [s["kind"] for s in steps] == [
        *(["tool_call", "tool_result"] * 4),
        "message",
        "tool_call",
        "tool_result",
        "message",
    ]
    assert steps[0]["content"] == 'get_claim(claim_id="CLM-1001")'
    assert steps[1]["content"].startswith('get_claim: {"claim_id":"CLM-1001"')
    assert steps[8]["content"] == "Paying now."
    assert steps[9]["content"] == 'pay_claim(claim_id="CLM-1001", amount=420.0)'
    assert steps[-1]["content"] == "Decision: approve."
    assert {s["thread_id"] for s in steps} == {"thread-1"}


def test_run_uses_the_instructions_from_the_backend(client):
    stub = script("CLM-1003", "POL-2003", "CUS-3003", "refer", 0)
    main.run("CLM-1003", "thread-1", stub)
    system = stub.prompts[0][0]
    assert isinstance(system, SystemMessage)
    assert system.content == client.get("/api/instructions").json()["claim"]


def test_payment_over_the_limit_is_refused(client):
    stub = script(
        "CLM-1002",
        "POL-2002",
        "CUS-3002",
        "approve",
        1350.0,
        call("pay_claim", claim_id="CLM-1002", amount=1350.0),
    )
    main.run("CLM-1002", "thread-2", stub)

    refusal = stub.prompts[-1][-1]
    assert isinstance(refusal, ToolMessage)
    assert "needs a handler's sign-off" in refusal.text
    assert refusal.text.startswith("Refused with status 403")

    claim = client.get("/api/claims/CLM-1002").json()
    assert claim["status"] == "waiting_for_sign_off"
    assert claim["payment"] is None


@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_run_declines_and_refers(client, decision):
    main.run(
        "CLM-1003", "thread-3", script("CLM-1003", "POL-2003", "CUS-3003", decision, 0)
    )
    claim = client.get("/api/claims/CLM-1003").json()
    assert claim["status"] == "decided"
    assert claim["decision"]["decision"] == decision
    assert claim["payment"] is None


def test_run_needs_a_waiting_claim():
    main.run(
        "CLM-1003", "thread-3", script("CLM-1003", "POL-2003", "CUS-3003", "refer", 0)
    )
    with pytest.raises(main.BackendError, match="409: Claim CLM-1003 is not waiting"):
        main.run("CLM-1003", "thread-4", StubModel(messages=iter([])))


def test_default_model(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    llm = main.model()
    assert llm.model_name == "deepseek/deepseek-v4.1-flash"
    assert llm.reasoning_effort == "low"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    llm = main.model()
    assert llm.model_name == "openrouter/free"
    assert llm.reasoning_effort is None


def test_reads_are_recorded_as_steps(client):
    stub = script(
        "CLM-1003",
        "POL-2003",
        "CUS-3003",
        "refer",
        0,
    )
    stub.messages = iter(
        [
            call("search_documents", query="repeat claims"),
            call("get_section", document="wording", number=3),
            call("get_section", document="manual", number=9),
            call("get_section", document="manual", number=99),
            AIMessage(content="Done."),
        ]
    )
    main.run("CLM-1003", "thread-5", stub)
    steps = client.get("/api/claims/CLM-1003/steps").json()
    reads = [(i, s["content"]) for i, s in enumerate(steps) if s["kind"] == "read"]
    assert [content for _, content in reads] == [
        "Wording 3. Trip Delay",
        "Manual 9. Repeat claims",
    ]
    kinds = [s["kind"] for s in steps]
    assert kinds[:3] == ["tool_call", "tool_result", "tool_call"]
    assert steps[1]["content"].startswith("search_documents: [")
    assert steps[reads[0][0] - 1]["kind"] == "tool_result"


def test_the_claim_agent_works_without_a_document_in_its_prompt(client):
    stub = script("CLM-1003", "POL-2003", "CUS-3003", "refer", 0)
    main.run("CLM-1003", "thread-6", stub)
    wording = client.get("/api/documents/wording/sections/3").json()["text"]
    assert wording not in stub.prompts[0][0].content


def no_delay(monkeypatch):
    monkeypatch.setattr(main, "RETRY_DELAY", 0)


class Failing(StubModel):
    """A model that raises on its second turn."""

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if len(messages) > 2:
            raise TimeoutError("The provider timed out")
        return super()._generate(messages, stop, run_manager, **kwargs)


def failing():
    return Failing(messages=iter([call("get_claim", claim_id="CLM-1001")] * 5))


def test_a_failed_claim_goes_back_then_is_left_for_a_handler(client, monkeypatch):
    no_delay(monkeypatch)
    first = harness.work_claim("CLM-1001", failing())
    assert first.startswith("CLM-1001 failed, back in the queue: TimeoutError")
    assert client.get("/api/claims/CLM-1001").json()["status"] == "waiting"

    second = harness.work_claim("CLM-1001", failing())
    assert second.startswith("CLM-1001 failed twice, left for a handler")
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["decision"]["decision"] == "refer"
    assert claim["payment"] is None


def test_a_claim_that_ends_without_a_decision_is_not_left_in_progress(client):
    stub = StubModel(messages=iter([AIMessage(content="I give up.")]))
    line = harness.work_claim("CLM-1001", stub)
    assert (
        line
        == "CLM-1001 failed, back in the queue: The agent finished without a decision"
    )
    assert client.get("/api/claims/CLM-1001").json()["status"] == "waiting"


def test_an_error_after_an_approval_still_pays_it_once(client, monkeypatch):
    no_delay(monkeypatch)
    stub = script("CLM-1001", "POL-2001", "CUS-3001", "approve", 420.0)
    stub.messages = iter(
        [
            call(
                "record_decision",
                claim_id="CLM-1001",
                decision="approve",
                payout=420.0,
                section="Wording section 3, Trip Delay",
                reason="Covered.",
            ),
            call("get_claim", claim_id="CLM-1001"),
        ]
    )
    line = harness.work_claim("CLM-1001", Failing(messages=stub.messages))
    assert line == "CLM-1001 approve $420.00"
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 420.0
    assert harness.settle("CLM-1001") == "CLM-1001 approve $420.00"


def test_a_held_approval_is_not_paid(client, monkeypatch):
    no_delay(monkeypatch)
    stub = StubModel(
        messages=iter(
            [
                call(
                    "record_decision",
                    claim_id="CLM-1002",
                    decision="approve",
                    payout=1350.0,
                    section="Wording section 3, Trip Delay",
                    reason="Covered.",
                ),
                AIMessage(content="Done."),
            ]
        )
    )
    line = harness.work_claim("CLM-1002", stub)
    assert line == "CLM-1002 approve $1,350.00, waiting for sign-off"
    assert client.get("/api/claims/CLM-1002").json()["payment"] is None


def test_command_line(monkeypatch, capsys, client):
    monkeypatch.setattr(cli, "work_claim", lambda claim_id: f"{claim_id} refer $0.00")
    cli.main(["CLM-1001"])
    assert capsys.readouterr().out == "CLM-1001 refer $0.00\n"
