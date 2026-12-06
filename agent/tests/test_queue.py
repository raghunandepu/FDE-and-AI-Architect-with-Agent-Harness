import sqlite3
from contextlib import closing

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from agent import __main__ as cli
from agent import harness, main
from agent.tests.test_agent import Failing, StubModel, call


def leave_waiting(database, *claim_ids):
    """Mark every claim decided except the named ones."""
    marks = ", ".join("?" for _ in claim_ids)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute(
            f"UPDATE claims SET status = 'decided' WHERE claim_id NOT IN ({marks})",  # noqa: S608
            claim_ids,
        )


def claim_models(monkeypatch, *models):
    """Hand each new claim agent the next stub model."""
    queue = iter(models)
    monkeypatch.setattr(main, "model", lambda: next(queue))


def claim_agent(claim_id, decision="approve", payout=420.0, pay=True):
    messages = [
        call(
            "record_decision",
            claim_id=claim_id,
            decision=decision,
            payout=payout,
            section="Wording section 3, Trip Delay",
            reason="Covered.",
        )
    ]
    if pay and decision == "approve":
        messages.append(call("pay_claim", claim_id=claim_id, amount=payout))
    return StubModel(messages=iter([*messages, AIMessage(content="Done.")]))


def failing_claim_agent():
    return Failing(messages=iter([call("get_claim", claim_id="CLM-1001")] * 5))


def todos(*items):
    return call(
        "save_todos", items=[{"text": text, "status": status} for text, status in items]
    )


def queue_agent(*messages):
    return StubModel(messages=iter([*messages, AIMessage(content="Finished.")]))


def tool_lines(stub, name):
    return [
        m.text
        for m in stub.prompts[-1]
        if isinstance(m, ToolMessage) and m.name == name
    ]


def test_the_queue_agents_tools_are_named_after_operations(client):
    operations = {
        operation["operationId"]
        for path in client.get("/openapi.json").json()["paths"].values()
        for operation in path.values()
    }
    names = [t.name for t in harness.QueueRun(1, 1).tools()]
    assert names == ["list_claims", "save_todos", "work_claim", "finish_run"]
    assert set(names) - operations == {"work_claim"}


def test_the_queue_agent_plans_and_works_the_queue(
    monkeypatch, capsys, client, database
):
    leave_waiting(database, "CLM-1001", "CLM-1002", "CLM-1003")
    claim_models(
        monkeypatch,
        claim_agent("CLM-1001"),
        claim_agent("CLM-1002", payout=1350.0),
        claim_agent("CLM-1003", "refer", 0),
    )
    stub = queue_agent(
        call("list_claims"),
        todos(("Work CLM-1001", "to_do"), ("Summarize", "to_do")),
        call("work_claim", claim_id="CLM-1001"),
        todos(("Work CLM-1001", "done"), ("Summarize", "to_do")),
        call("work_claim", claim_id="CLM-1002"),
        call("work_claim", claim_id="CLM-1003"),
        todos(("Work CLM-1001", "done"), ("Summarize", "done")),
        call("finish_run", summary="Two approved, one referred."),
    )
    harness.work_queue(0, stub)

    assert tool_lines(stub, "work_claim") == [
        "CLM-1001 approve $420.00",
        "CLM-1002 approve $1,350.00, waiting for sign-off",
        "CLM-1003 refer $0.00",
    ]
    assert "CLM-1002" in tool_lines(stub, "list_claims")[0]
    claims = {c["claim_id"]: c for c in client.get("/api/claims").json()}
    assert claims["CLM-1001"]["status"] == "decided"
    assert claims["CLM-1002"]["status"] == "waiting_for_sign_off"
    run = client.get("/api/runs/latest").json()
    assert run["cap"] == 3
    assert run["summary"] == "Two approved, one referred."
    assert run["todos"] == [
        {"text": "Work CLM-1001", "status": "done"},
        {"text": "Summarize", "status": "done"},
    ]
    assert capsys.readouterr().out.splitlines()[:3] == tool_lines(stub, "work_claim")


def test_the_cap_leaves_the_rest_waiting(monkeypatch, client):
    claim_models(monkeypatch, claim_agent("CLM-1001"), claim_agent("CLM-1002"))
    stub = queue_agent(
        call("work_claim", claim_id="CLM-1001"),
        call("work_claim", claim_id="CLM-1002"),
        call("work_claim", claim_id="CLM-1003"),
        call("finish_run", summary="Two worked."),
    )
    harness.work_queue(2, stub)
    assert tool_lines(stub, "work_claim")[-1] == (
        "The cap of 2 claims for this run is reached"
    )
    assert client.get("/api/runs/latest").json()["cap"] == 2
    statuses = [c["status"] for c in client.get("/api/claims").json()]
    assert statuses.count("waiting") == 23
    assert statuses.count("decided") == 2


def test_a_retry_does_not_use_another_slot(monkeypatch, client):
    claim_models(monkeypatch, failing_claim_agent(), claim_agent("CLM-1001"))
    stub = queue_agent(
        call("work_claim", claim_id="CLM-1001"),
        call("work_claim", claim_id="CLM-1001"),
        call("finish_run", summary="One worked."),
    )
    harness.work_queue(1, stub)
    first, second = tool_lines(stub, "work_claim")
    assert first.startswith("CLM-1001 failed, back in the queue")
    assert second == "CLM-1001 approve $420.00"
    assert client.get("/api/claims/CLM-1001").json()["status"] == "decided"


def test_a_failed_claim_does_not_stop_the_run(monkeypatch, client, database):
    leave_waiting(database, "CLM-1001", "CLM-1002", "CLM-1003")
    claim_models(
        monkeypatch,
        failing_claim_agent(),
        claim_agent("CLM-1002"),
        claim_agent("CLM-1003", "decline", 0),
        claim_agent("CLM-1001"),
    )
    stub = queue_agent(
        call("work_claim", claim_id="CLM-1001"),
        call("work_claim", claim_id="CLM-1002"),
        call("work_claim", claim_id="CLM-1003"),
        call("finish_run", summary="Too early."),
        call("work_claim", claim_id="CLM-1001"),
        call("finish_run", summary="All worked."),
    )
    harness.work_queue(0, stub)
    lines = tool_lines(stub, "work_claim")
    assert lines[0].startswith("CLM-1001 failed, back in the queue")
    assert lines[1:] == [
        "CLM-1002 approve $420.00",
        "CLM-1003 decline $0.00",
        "CLM-1001 approve $420.00",
    ]
    finishes = tool_lines(stub, "finish_run")
    assert finishes == [
        "Not finished: still to work within the cap: CLM-1001",
        "Run finished",
    ]
    assert client.get("/api/runs/latest").json()["summary"] == "All worked."


def test_a_claim_that_fails_twice_is_left_for_a_handler(monkeypatch, client, database):
    leave_waiting(database, "CLM-1001")
    claim_models(monkeypatch, failing_claim_agent(), failing_claim_agent())
    stub = queue_agent(
        call("work_claim", claim_id="CLM-1001"),
        call("work_claim", claim_id="CLM-1001"),
        todos(("Work CLM-1001", "left_for_handler")),
        call("finish_run", summary="One left for a handler."),
    )
    harness.work_queue(0, stub)
    assert tool_lines(stub, "work_claim")[1].startswith(
        "CLM-1001 failed twice, left for a handler"
    )
    run = client.get("/api/runs/latest").json()
    assert run["todos"] == [{"text": "Work CLM-1001", "status": "left_for_handler"}]
    assert run["finished_at"]
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["decision"]["decision"] == "refer"


def test_a_claim_that_is_not_waiting_is_refused(monkeypatch, client, database):
    leave_waiting(database, "CLM-1001")
    stub = queue_agent(
        call("work_claim", claim_id="CLM-1002"),
        call("work_claim", claim_id="CLM-1001"),
        call("finish_run", summary="x"),
    )
    claim_models(monkeypatch, claim_agent("CLM-1001"))
    harness.work_queue(0, stub)
    assert tool_lines(stub, "work_claim")[0] == "CLM-1002 is not waiting"


def test_a_queue_agent_that_stops_early_is_resumed_once(
    monkeypatch, capsys, client, database
):
    leave_waiting(database)
    stub = StubModel(
        messages=iter(
            [
                AIMessage(content="I think that's all."),
                call("finish_run", summary="Nothing to do."),
                AIMessage(content="Finished."),
            ]
        )
    )
    harness.work_queue(0, stub)
    assert "I think that's all." in capsys.readouterr().out
    assert client.get("/api/runs/latest").json()["summary"] == "Nothing to do."


def test_a_queue_agent_that_never_finishes_fails_the_run(client, database):
    leave_waiting(database)
    stub = StubModel(
        messages=iter([AIMessage(content="One."), AIMessage(content="Two.")])
    )
    with pytest.raises(RuntimeError, match="Run 1 did not finish"):
        harness.work_queue(0, stub)
    assert client.get("/api/runs/latest").json()["finished_at"] is None


def test_claims_left_in_progress_go_back_in_the_queue(monkeypatch, client, database):
    client.post("/api/claims/CLM-1004/start", json={"thread_id": "old"})
    leave_waiting(database, "CLM-1004")
    claim_models(monkeypatch, claim_agent("CLM-1004"))
    stub = queue_agent(
        call("work_claim", claim_id="CLM-1004"),
        call("finish_run", summary="x"),
    )
    harness.work_queue(0, stub)
    assert tool_lines(stub, "work_claim") == ["CLM-1004 approve $420.00"]


def test_finish_run_names_the_missed_claims(monkeypatch, client, database):
    leave_waiting(database, "CLM-1001")
    claim_models(monkeypatch, claim_agent("CLM-1001"))
    stub = queue_agent(
        call("finish_run", summary="Too early."),
        call("work_claim", claim_id="CLM-1001"),
        call("finish_run", summary="Done."),
    )
    harness.work_queue(5, stub)
    assert tool_lines(stub, "finish_run") == [
        "Not finished: still to work within the cap: CLM-1001",
        "Run finished",
    ]


def test_command_line(monkeypatch, capsys, client):
    queue_calls = []
    monkeypatch.setattr(cli, "work_queue", queue_calls.append)
    cli.main([])
    cli.main(["--limit", "5"])
    assert queue_calls == [0, 5]

    monkeypatch.setattr(cli, "work_claim", lambda claim_id: f"{claim_id} refer $0.00")
    cli.main(["CLM-1001"])
    assert capsys.readouterr().out == "CLM-1001 refer $0.00\n"
    with pytest.raises(SystemExit):
        cli.main(["CLM-1001", "--limit", "5"])


def test_command_line_prints_the_reason(monkeypatch, capsys, client):
    claim_models(monkeypatch, claim_agent("CLM-1001"))
    cli.main(["CLM-1001"])
    assert capsys.readouterr().out == "CLM-1001 approve $420.00\nCovered.\n"
