export type Status = "waiting" | "in_progress" | "awaiting_signoff" | "decided";
export type Outcome = "approve" | "decline" | "refer";

export interface ClaimSummary {
  claim_id: string;
  customer_name: string;
  claim_type: string;
  summary: string;
  submitted_on: string;
  amount_claimed: number;
  status: Status;
}

export interface Item {
  description: string;
  category: string;
  amount: number;
}

export interface ClaimDocument {
  name: string;
  type: string;
  content: string;
}

export interface Decision {
  outcome: Outcome;
  payout: number;
  reason: string;
  policy_section: string;
  calculation: string;
}

export interface ClaimEvent {
  id: number;
  at: string;
  kind: string;
  text: string;
}

export interface ClaimDetail extends ClaimSummary {
  policy_id: string;
  customer_id: string;
  incident_date: string;
  incident_location: string;
  story: string;
  items: Item[];
  documents: ClaimDocument[];
  decision: Decision | null;
  signed_off_by: string | null;
  paid_amount: number | null;
  events: ClaimEvent[];
}

export interface Policy {
  policy_id: string;
  plan: string;
  add_ons: { add_on: string; name: string; effect: string }[];
  purchased_on: string;
  trip: {
    destination: string;
    departs_on: string;
    returns_on: string;
    trip_cost: number;
  };
  travelers: string[];
}

export interface Handler {
  handler_id: string;
  name: string;
  role: string;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  if (!response.ok)
    throw new Error(`${path} returned ${String(response.status)}`);
  return (await response.json()) as T;
}

export const listClaims = () => request<ClaimSummary[]>("/api/claims");
export const getClaim = (id: string) =>
  request<ClaimDetail>(`/api/claims/${id}`);
export const getPolicy = (id: string) => request<Policy>(`/api/policies/${id}`);
export const listHandlers = () => request<Handler[]>("/api/handlers");
export const getInstructions = () =>
  request<{ text: string }>("/api/instructions");
export const signOff = (claimId: string, handlerId: string) =>
  request<ClaimDetail>(`/api/claims/${claimId}/sign-off`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ handler_id: handlerId }),
  });
