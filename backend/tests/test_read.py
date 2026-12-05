from pathlib import Path

from fastapi.testclient import TestClient

from backend import db
from backend.main import app

client = TestClient(app)
ROOT = Path(__file__).resolve().parents[2]


def test_queue_is_seeded_and_waiting():
    claims = client.get("/api/claims").json()
    assert len(claims) == 25
    assert {c["status"] for c in claims} == {"waiting"}
    assert claims[0]["claim_id"] == "CLM-1001"
    assert claims[0]["customer_name"] == "Maya Patel"


def test_claim_detail():
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["policy_id"] == "POL-2001"
    assert len(claim["items"]) == 3
    assert len(claim["documents"]) == 4
    assert claim["decision"] is None
    assert claim["events"] == []


def test_policy_has_plan_limits_and_add_ons():
    policy = client.get("/api/policies/POL-2001").json()
    assert policy["plan"] == "premium"
    assert policy["plan_limits"]["trip_delay_max"] == 800
    with_add_on = next(
        p
        for p in (
            client.get(f"/api/policies/POL-{n}").json() for n in range(2001, 2051)
        )
        if p["add_ons"]
    )
    assert with_add_on["add_ons"][0]["effect"]


def test_history_has_no_contact_details():
    history = client.get("/api/customers/CUS-3001/history").json()
    assert history["name"] == "Maya Patel"
    assert history["previous_claims"][0]["claim_id"] == "CLM-0412"
    text = str(history)
    for private in ("email", "phone", "address", "date_of_birth", "example.com"):
        assert private not in text


def test_handlers():
    handlers = client.get("/api/handlers").json()
    assert [h["handler_id"] for h in handlers] == ["HND-01", "HND-02", "HND-03"]


def test_texts():
    wording = client.get("/api/policy-wording").json()["text"]
    assert wording == (ROOT / "data" / "policy_wording.md").read_text(encoding="utf-8")
    assert "UnderCover Agent" in client.get("/api/instructions").json()["text"]


def test_not_found():
    for path in (
        "/api/claims/CLM-0",
        "/api/policies/POL-0",
        "/api/customers/CUS-0/history",
    ):
        assert client.get(path).status_code == 404


def test_every_operation_is_documented():
    for path, methods in app.openapi()["paths"].items():
        for method, op in methods.items():
            assert op["operationId"], (path, method)
            assert op.get("description"), (path, method)
            for param in op.get("parameters", []):
                assert param["required"], (path, method)


def test_answer_key_is_never_referenced():
    for folder in ("backend", "agent"):
        for path in (ROOT / folder).rglob("*.py"):
            if path.name != "test_read.py":
                assert "evals" not in path.read_text(encoding="utf-8"), path


def test_database_is_created_once():
    client.get("/api/claims")
    assert db.DB_PATH.exists()
