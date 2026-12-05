"""The UnderCover backend."""

import json
import sqlite3
from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException

from backend import db
from backend.models import (
    AddOn,
    ClaimDetail,
    ClaimSummary,
    CustomerHistory,
    Handler,
    PolicyDetail,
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
