import pytest
from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def decision(outcome="approve", payout=420.0):
    return {
        "outcome": outcome,
        "payout": payout,
        "reason": "Covered.",
        "policy_section": "Section 3",
        "calculation": "245 + 95 + 80",
    }


def start(claim_id="CLM-1001"):
    return client.post(f"/api/claims/{claim_id}/start")


def decide(body, claim_id="CLM-1001"):
    return client.post(f"/api/claims/{claim_id}/decision", json=body)


def pay(amount, claim_id="CLM-1001"):
    return client.post(f"/api/claims/{claim_id}/pay", json={"amount": amount})


def sign_off(handler_id="HND-01", claim_id="CLM-1001"):
    return client.post(
        f"/api/claims/{claim_id}/sign-off", json={"handler_id": handler_id}
    )


def status(claim_id="CLM-1001"):
    return client.get(f"/api/claims/{claim_id}").json()["status"]


def test_full_flow_under_the_limit():
    assert start().json()["status"] == "in_progress"
    client.post(
        "/api/claims/CLM-1001/events", json={"kind": "tool_call", "text": "get_claim"}
    )
    assert decide(decision()).json()["status"] == "decided"
    paid = pay(420.0).json()
    assert paid["paid_amount"] == 420.0
    assert paid["decision"]["outcome"] == "approve"
    assert [e["kind"] for e in paid["events"]] == [
        "status",
        "tool_call",
        "status",
        "status",
    ]
    assert paid["events"][-1]["text"] == "Paid $420.00"


def test_over_limit_is_blocked_until_sign_off():
    start()
    assert decide(decision(payout=1250.0)).json()["status"] == "awaiting_signoff"
    blocked = pay(1250.0)
    assert blocked.status_code == 409
    assert client.get("/api/claims/CLM-1001").json()["paid_amount"] is None
    signed = sign_off().json()
    assert signed["status"] == "decided"
    assert signed["signed_off_by"] == "HND-01"
    assert signed["paid_amount"] == 1250.0
    assert pay(1250.0).status_code == 409


def test_pay_rules():
    start()
    assert pay(420.0).status_code == 409
    decide(decision())
    assert pay(100.0).status_code == 409
    assert pay(420.0).status_code == 200
    assert pay(420.0).status_code == 409


@pytest.mark.parametrize("outcome", ["decline", "refer"])
def test_cannot_pay_a_claim_that_is_not_approved(outcome):
    start()
    decide(decision(outcome, 0.0))
    assert status() == "decided"
    assert pay(0.0).status_code == 409


def test_sign_off_rules():
    assert sign_off().status_code == 409
    start()
    decide(decision(payout=1250.0))
    assert sign_off("HND-99").status_code == 404
    assert sign_off("HND-02").status_code == 200


def test_decision_rules():
    assert decide(decision()).status_code == 409
    start()
    assert start().status_code == 409
    assert decide(decision(payout=0.0)).status_code == 422
    assert decide(decision("decline", 50.0)).status_code == 422
    assert decide(decision()).status_code == 200
    assert decide(decision()).status_code == 409


def test_unknown_claim():
    assert start("CLM-0").status_code == 404
    assert pay(1.0, "CLM-0").status_code == 404
    assert (
        client.post(
            "/api/claims/CLM-0/events", json={"kind": "message", "text": "x"}
        ).status_code
        == 404
    )


def test_reset():
    start()
    decide(decision())
    assert client.post("/api/reset").status_code == 200
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "waiting"
    assert claim["decision"] is None
    assert claim["events"] == []
