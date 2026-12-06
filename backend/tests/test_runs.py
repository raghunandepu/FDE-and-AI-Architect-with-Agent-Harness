def start(client, claim_id="CLM-1001"):
    client.post(f"/api/claims/{claim_id}/start", json={"thread_id": "t"})


def test_no_run_yet(client):
    assert client.get("/api/runs/latest").status_code == 404


def test_start_run_and_todos(client):
    run = client.post("/api/runs", json={"cap": 5}).json()
    assert run["cap"] == 5
    assert run["todos"] == []
    assert run["summary"] is None
    items = [
        {"text": "Work CLM-1001", "status": "to_do"},
        {"text": "Work CLM-1002", "status": "to_do"},
        {"text": "Summarize", "status": "to_do"},
    ]
    saved = client.put(f"/api/runs/{run['run_id']}/todos", json={"items": items})
    assert saved.json()["todos"] == items
    items[0]["status"] = "done"
    client.put(f"/api/runs/{run['run_id']}/todos", json={"items": items[:2]})
    latest = client.get("/api/runs/latest").json()
    assert latest["todos"] == items[:2]


def test_todo_errors(client):
    run_id = client.post("/api/runs", json={"cap": 1}).json()["run_id"]
    bad = {"items": [{"text": "x", "status": "maybe"}]}
    assert client.put(f"/api/runs/{run_id}/todos", json=bad).status_code == 422
    ok = {"items": []}
    assert client.put("/api/runs/99/todos", json=ok).status_code == 404


def test_finish_run(client):
    run_id = client.post("/api/runs", json={"cap": 1}).json()["run_id"]
    finished = client.post(f"/api/runs/{run_id}/finish", json={"summary": "Done."})
    assert finished.json()["summary"] == "Done."
    assert finished.json()["finished_at"]
    again = client.post(f"/api/runs/{run_id}/finish", json={"summary": "Again."})
    assert again.status_code == 409


def test_a_first_failure_puts_the_claim_back(client):
    start(client)
    claim = client.post("/api/claims/CLM-1001/failure", json={"error": "Timeout"})
    assert claim.json()["status"] == "waiting"
    assert claim.json()["decision"] is None
    decision = {
        "decision": "decline",
        "payout": 0,
        "section": "S",
        "reason": "R",
    }
    assert (
        client.post("/api/claims/CLM-1001/decision", json=decision).status_code == 409
    )


def test_a_second_failure_leaves_it_for_a_handler(client):
    start(client)
    client.post("/api/claims/CLM-1001/failure", json={"error": "Slow"})
    start(client)
    response = client.post("/api/claims/CLM-1001/failure", json={"error": "Timeout"})
    claim = response.json()
    assert claim["status"] == "decided"
    assert claim["decision"]["decision"] == "refer"
    assert claim["decision"]["payout"] == 0
    assert claim["decision"]["section"] == "Not decided"
    assert "failed twice" in claim["decision"]["reason"]
    assert "Timeout" in claim["decision"]["reason"]
    pay = client.post("/api/claims/CLM-1001/payment", json={"amount": 1})
    assert pay.status_code == 409


def test_failure_needs_a_claim_in_progress(client):
    response = client.post("/api/claims/CLM-1001/failure", json={"error": "x"})
    assert response.status_code == 409
    start(client)
    client.post("/api/claims/CLM-1001/failure", json={"error": "x"})
    assert (
        client.post("/api/claims/CLM-1001/failure", json={"error": "x"}).status_code
        == 409
    )
