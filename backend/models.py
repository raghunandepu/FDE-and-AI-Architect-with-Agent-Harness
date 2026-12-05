"""Request and response models."""

from typing import Any, Literal

from pydantic import BaseModel

Outcome = Literal["approve", "decline", "refer"]
Status = Literal["waiting", "in_progress", "awaiting_signoff", "decided"]


class Item(BaseModel):
    description: str
    category: str
    amount: float


class Document(BaseModel):
    name: str
    type: str
    content: str


class Decision(BaseModel):
    outcome: Outcome
    payout: float
    reason: str
    policy_section: str
    calculation: str


class Event(BaseModel):
    id: int
    at: str
    kind: str
    text: str


class ClaimSummary(BaseModel):
    claim_id: str
    customer_name: str
    claim_type: str
    summary: str
    submitted_on: str
    amount_claimed: float
    status: Status


class ClaimDetail(ClaimSummary):
    policy_id: str
    customer_id: str
    incident_date: str
    incident_location: str
    story: str
    items: list[Item]
    documents: list[Document]
    decision: Decision | None
    signed_off_by: str | None
    paid_amount: float | None
    events: list[Event]


class Trip(BaseModel):
    destination: str
    departs_on: str
    returns_on: str
    trip_cost: float


class AddOn(BaseModel):
    add_on: str
    name: str
    effect: str


class PolicyDetail(BaseModel):
    policy_id: str
    customer_id: str
    plan: str
    add_ons: list[AddOn]
    purchased_on: str
    sold_through: str
    trip: Trip
    travelers: list[str]
    status: str
    plan_limits: dict[str, Any]


class CustomerHistory(BaseModel):
    customer_id: str
    name: str
    previous_claims: list[dict[str, Any]]


class Handler(BaseModel):
    handler_id: str
    name: str
    role: str
    email: str
    can_approve_over_limit: bool


class Text(BaseModel):
    text: str


class EventBody(BaseModel):
    kind: Literal["tool_call", "tool_result", "message"]
    text: str


class PayBody(BaseModel):
    amount: float


class SignOffBody(BaseModel):
    handler_id: str
