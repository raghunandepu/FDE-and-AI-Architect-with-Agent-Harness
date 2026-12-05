"""The UnderCover backend."""

import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException

from backend import db
from backend.models import (
    AddOn,
    ClaimDetail,
    ClaimSummary,
    CustomerHistory,
    Decision,
    EventBody,
    Handler,
    PayBody,
    PolicyDetail,
    SignOffBody,
    Text,
)

app = FastAPI(title="UnderCover")


def get_db() -> Iterator[sqlite3.Connection]:
    """Open a database connection for one request."""
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


Conn = Annotated[sqlite3.Connection, Depends(get_db)]


def one(conn: sqlite3.Connection, sql: str, key: str, what: str) -> sqlite3.Row:
    """Fetch one row by key, or raise a 404 naming what is missing."""
    row = conn.execute(sql, (key,)).fetchone()
    if row is None:
        raise HTTPException(404, f"{what} {key} not found")
    return row


def claim_row(conn: sqlite3.Connection, claim_id: str) -> sqlite3.Row:
    """Fetch a claim row, or raise a 404."""
    return one(conn, "SELECT * FROM claims WHERE claim_id = ?", claim_id, "Claim")


def claim_detail(conn: sqlite3.Connection, claim_id: str) -> ClaimDetail:
    """Build the full claim, with its decision and activity."""
    row = claim_row(conn, claim_id)
    name = conn.execute(
        "SELECT name FROM customers WHERE customer_id = ?", (row["customer_id"],)
    ).fetchone()["name"]
    events = conn.execute(
        "SELECT id, at, kind, text FROM events WHERE claim_id = ? ORDER BY id",
        (claim_id,),
    ).fetchall()
    decision = row["decision"]
    return ClaimDetail.model_validate(
        json.loads(row["data"])
        | {
            "status": row["status"],
            "customer_name": name,
            "decision": json.loads(decision) if decision else None,
            "signed_off_by": row["signed_off_by"],
            "paid_amount": row["paid_amount"],
            "events": [dict(e) for e in events],
        }
    )


def add_event(conn: sqlite3.Connection, claim_id: str, kind: str, text: str) -> None:
    """Record one step of activity on a claim."""
    at = datetime.now(UTC).isoformat(timespec="seconds")
    conn.execute(
        "INSERT INTO events (claim_id, at, kind, text) VALUES (?, ?, ?, ?)",
        (claim_id, at, kind, text),
    )


def money(amount: float) -> str:
    """Format an amount in US dollars."""
    return f"${amount:,.2f}"


def conflict(message: str) -> HTTPException:
    """Build a 409 error."""
    return HTTPException(409, message)


def approved_decision(row: sqlite3.Row) -> Decision:
    """Return the claim's decision if it is an approval, or raise a 409."""
    if not row["decision"]:
        raise conflict("The claim has no decision")
    decision = Decision.model_validate_json(row["decision"])
    if decision.outcome != "approve":
        raise conflict("Only an approved claim can be paid")
    return decision


def record_payment(conn: sqlite3.Connection, claim_id: str, amount: float) -> None:
    """Record the payment and the activity for it."""
    conn.execute(
        "UPDATE claims SET paid_amount = ? WHERE claim_id = ?", (amount, claim_id)
    )
    add_event(conn, claim_id, "status", f"Paid {money(amount)}")


@app.get("/api/claims", operation_id="list_claims")
def list_claims(conn: Conn) -> list[ClaimSummary]:
    """List every claim in the queue with its status."""
    rows = conn.execute(
        "SELECT claims.data, claims.status, customers.name FROM claims "
        "JOIN customers USING (customer_id) ORDER BY claims.claim_id"
    ).fetchall()
    return [
        ClaimSummary.model_validate(
            json.loads(r["data"]) | {"status": r["status"], "customer_name": r["name"]}
        )
        for r in rows
    ]


@app.get("/api/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, conn: Conn) -> ClaimDetail:
    """Get one claim in full, with its decision and activity."""
    return claim_detail(conn, claim_id)


@app.get("/api/policies/{policy_id}", operation_id="get_policy")
def get_policy(policy_id: str, conn: Conn) -> PolicyDetail:
    """Get a policy with its plan limits and add-ons."""
    policy: dict[str, Any] = json.loads(
        one(conn, "SELECT data FROM policies WHERE policy_id = ?", policy_id, "Policy")[
            "data"
        ]
    )
    plan = json.loads(
        conn.execute(
            "SELECT data FROM plans WHERE plan = ?", (policy["plan"],)
        ).fetchone()["data"]
    )
    add_ons = [
        AddOn(
            **json.loads(
                conn.execute(
                    "SELECT data FROM add_ons WHERE add_on = ?", (a,)
                ).fetchone()["data"]
            )
        )
        for a in policy["add_ons"]
    ]
    return PolicyDetail.model_validate(
        policy | {"add_ons": add_ons, "plan_limits": plan}
    )


@app.get("/api/customers/{customer_id}/history", operation_id="get_customer_history")
def get_customer_history(customer_id: str, conn: Conn) -> CustomerHistory:
    """Get a customer's name and earlier claims, without contact details."""
    row = one(
        conn,
        "SELECT * FROM customers WHERE customer_id = ?",
        customer_id,
        "Customer",
    )
    return CustomerHistory(
        customer_id=customer_id,
        name=row["name"],
        previous_claims=json.loads(row["previous_claims"]),
    )


@app.get("/api/handlers", operation_id="list_handlers")
def list_handlers(conn: Conn) -> list[Handler]:
    """List the claims handlers."""
    rows = conn.execute("SELECT data FROM handlers ORDER BY handler_id").fetchall()
    return [Handler(**json.loads(r["data"])) for r in rows]


@app.get("/api/policy-wording", operation_id="get_policy_wording")
def get_policy_wording() -> Text:
    """Get the policy wording."""
    return Text(text=(db.DATA_DIR / "policy_wording.md").read_text(encoding="utf-8"))


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> Text:
    """Get the agent's instructions."""
    return Text(
        text=(db.ROOT / "backend" / "instructions.md").read_text(encoding="utf-8")
    )


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


@app.post("/api/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, conn: Conn) -> ClaimDetail:
    """Mark a waiting claim as in progress."""
    if claim_row(conn, claim_id)["status"] != "waiting":
        raise conflict("Only a waiting claim can be started")
    with conn:
        conn.execute(
            "UPDATE claims SET status = 'in_progress' WHERE claim_id = ?", (claim_id,)
        )
        add_event(conn, claim_id, "status", "The agent started on this claim")
    return claim_detail(conn, claim_id)


@app.post("/api/claims/{claim_id}/events", operation_id="add_event")
def post_event(claim_id: str, body: EventBody, conn: Conn) -> ClaimDetail:
    """Record one step of the agent's activity on a claim."""
    claim_row(conn, claim_id)
    with conn:
        add_event(conn, claim_id, body.kind, body.text)
    return claim_detail(conn, claim_id)


@app.post("/api/claims/{claim_id}/decision", operation_id="record_decision")
def record_decision(claim_id: str, body: Decision, conn: Conn) -> ClaimDetail:
    """Record the agent's decision on an in-progress claim."""
    if claim_row(conn, claim_id)["status"] != "in_progress":
        raise conflict("Only a claim in progress can be decided")
    if (body.outcome == "approve") != (body.payout > 0):
        raise HTTPException(
            422, "A payout is required to approve and must be 0 otherwise"
        )
    over_limit = body.payout > db.APPROVAL_LIMIT
    status = "awaiting_signoff" if over_limit else "decided"
    with conn:
        conn.execute(
            "UPDATE claims SET decision = ?, status = ? WHERE claim_id = ?",
            (body.model_dump_json(), status, claim_id),
        )
        add_event(conn, claim_id, "status", f"Decision recorded: {body.outcome}")
    return claim_detail(conn, claim_id)


@app.post("/api/claims/{claim_id}/pay", operation_id="pay_claim")
def pay_claim(claim_id: str, body: PayBody, conn: Conn) -> ClaimDetail:
    """Pay an approved claim, once, for exactly its payout."""
    row = claim_row(conn, claim_id)
    decision = approved_decision(row)
    if row["paid_amount"] is not None:
        raise conflict("The claim has already been paid")
    if body.amount != decision.payout:
        raise conflict(f"The payout is {money(decision.payout)}")
    if decision.payout > db.APPROVAL_LIMIT and not row["signed_off_by"]:
        raise conflict("A handler must sign off before this payment")
    with conn:
        record_payment(conn, claim_id, body.amount)
    return claim_detail(conn, claim_id)


@app.post("/api/claims/{claim_id}/sign-off", operation_id="sign_off_claim")
def sign_off_claim(claim_id: str, body: SignOffBody, conn: Conn) -> ClaimDetail:
    """Sign off a payout over the limit, which releases the payment."""
    row = claim_row(conn, claim_id)
    handler = json.loads(
        one(
            conn,
            "SELECT data FROM handlers WHERE handler_id = ?",
            body.handler_id,
            "Handler",
        )["data"]
    )
    if row["status"] != "awaiting_signoff":
        raise conflict("The claim is not awaiting sign-off")
    if not handler["can_approve_over_limit"]:
        raise HTTPException(
            403, f"{handler['name']} cannot sign off payouts over the limit"
        )
    payout = approved_decision(row).payout
    with conn:
        conn.execute(
            "UPDATE claims SET signed_off_by = ?, status = 'decided' "
            "WHERE claim_id = ?",
            (body.handler_id, claim_id),
        )
        add_event(conn, claim_id, "status", f"Signed off by {handler['name']}")
        record_payment(conn, claim_id, payout)
    return claim_detail(conn, claim_id)


@app.post("/api/reset", operation_id="reset_claims")
def reset_claims(conn: Conn) -> dict[str, str]:
    """Return every claim to waiting and clear all decisions and activity."""
    db.seed(conn)
    return {"status": "ok"}
