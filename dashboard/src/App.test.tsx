import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "./App";
import type { ClaimDetail, ClaimSummary } from "./api";

const summary = (
  claim_id: string,
  status: ClaimSummary["status"],
): ClaimSummary => ({
  claim_id,
  customer_name: "Maya Patel",
  claim_type: "trip_delay",
  summary: "Flight canceled",
  submitted_on: "2026-06-24",
  amount_claimed: 1420,
  status,
});

const detail = (status: ClaimDetail["status"]): ClaimDetail => ({
  ...summary("CLM-1001", status),
  policy_id: "POL-2001",
  customer_id: "CUS-3001",
  incident_date: "2026-06-18",
  incident_location: "Rome, Italy",
  story: "My flight was canceled.",
  items: [{ description: "Hotel", category: "accommodation", amount: 245 }],
  documents: [{ name: "Hotel receipt", type: "receipt", content: "Paid." }],
  decision: null,
  signed_off_by: null,
  paid_amount: null,
  events: [],
});

const decided = (status: ClaimDetail["status"]): ClaimDetail => ({
  ...detail(status),
  decision: {
    outcome: "approve",
    payout: 1250,
    reason: "Covered by section 3.",
    policy_section: "Section 3",
    calculation: "245 + 1005",
  },
  events: [
    {
      id: 1,
      at: "2026-06-24T10:00:00+00:00",
      kind: "tool_call",
      text: "get_claim",
    },
  ],
});

const policy = {
  policy_id: "POL-2001",
  plan: "premium",
  add_ons: [{ add_on: "x", name: "Electronics Plus", effect: "y" }],
  purchased_on: "2026-04-22",
  trip: {
    destination: "Rome, Italy",
    departs_on: "2026-06-10",
    returns_on: "2026-06-18",
    trip_cost: 3100,
  },
  travelers: ["Maya Patel"],
};

const handlers = [
  { handler_id: "HND-01", name: "Dana Whitfield", role: "Senior" },
  { handler_id: "HND-02", name: "Marcus Oyelaran", role: "Handler" },
];

let routes: Partial<Record<string, () => Response>>;
const json =
  (body: unknown, status = 200) =>
  () =>
    new Response(JSON.stringify(body), { status });

beforeEach(() => {
  routes = {
    "/api/claims": json([
      summary("CLM-1001", "waiting"),
      summary("CLM-1002", "decided"),
    ]),
    "/api/policies/POL-2001": json(policy),
    "/api/handlers": json(handlers),
    "/api/instructions": json({ text: "You are the UnderCover Agent." }),
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) => {
      const route = routes[path];
      return Promise.resolve(
        route ? route() : new Response("", { status: 404 }),
      );
    }),
  );
  window.location.hash = "";
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("lists the queue with a count for each status", async () => {
  render(<App />);
  expect(await screen.findByText("CLM-1002")).toBeDefined();
  expect(screen.getAllByText("Waiting")).toHaveLength(2);
  expect(screen.getAllByText("Decided")).toHaveLength(2);
  expect(screen.getAllByText("$1,420.00")).toHaveLength(2);
});

it("says when the queue cannot be loaded", async () => {
  routes["/api/claims"] = json({}, 500);
  render(<App />);
  expect(
    await screen.findByText("The queue could not be loaded."),
  ).toBeDefined();
});

it("shows a waiting claim with no decision", async () => {
  routes["/api/claims/CLM-1001"] = json(detail("waiting"));
  window.location.hash = "#/claims/CLM-1001";
  render(<App />);
  expect(await screen.findByText("My flight was canceled.")).toBeDefined();
  expect(screen.getByText("No decision yet.")).toBeDefined();
  expect(screen.getByText("Nothing yet.")).toBeDefined();
  expect(
    await screen.findByText("Electronics Plus", { exact: false }),
  ).toBeDefined();
  expect(screen.getByText("Hotel receipt")).toBeDefined();
});

it("shows a decided claim with its decision, payment and activity", async () => {
  routes["/api/claims/CLM-1001"] = json({
    ...decided("decided"),
    signed_off_by: "HND-01",
    paid_amount: 1250,
  });
  window.location.hash = "#/claims/CLM-1001";
  render(<App />);
  expect(await screen.findByText("Covered by section 3.")).toBeDefined();
  expect(screen.getByText("Policy:")).toBeDefined();
  expect(screen.getByText("get_claim")).toBeDefined();
  expect(
    await screen.findByText("Signed off by Dana Whitfield."),
  ).toBeDefined();
  expect(
    screen.getAllByText("$1,250.00", { selector: "span.mono" }),
  ).toHaveLength(2);
  expect(screen.queryByText("Sign off and pay")).toBeNull();
});

it("signs off a claim that is waiting for sign-off", async () => {
  routes["/api/claims/CLM-1001"] = json(decided("awaiting_signoff"));
  routes["/api/claims/CLM-1001/sign-off"] = json({
    ...decided("decided"),
    signed_off_by: "HND-02",
    paid_amount: 1250,
  });
  window.location.hash = "#/claims/CLM-1001";
  render(<App />);
  const button = await screen.findByText("Sign off and pay");
  expect((button as HTMLButtonElement).disabled).toBe(true);
  await screen.findByText("Marcus Oyelaran");
  fireEvent.change(screen.getByRole("combobox"), {
    target: { value: "HND-02" },
  });
  fireEvent.click(button);
  expect(
    await screen.findByText("Signed off by Marcus Oyelaran."),
  ).toBeDefined();
  expect(screen.queryByText("Sign off and pay")).toBeNull();
});

it("reports a failed sign-off", async () => {
  routes["/api/claims/CLM-1001"] = json(decided("awaiting_signoff"));
  routes["/api/claims/CLM-1001/sign-off"] = json({}, 409);
  window.location.hash = "#/claims/CLM-1001";
  render(<App />);
  await screen.findByText("Marcus Oyelaran");
  fireEvent.change(screen.getByRole("combobox"), {
    target: { value: "HND-01" },
  });
  fireEvent.click(screen.getByText("Sign off and pay"));
  expect(await screen.findByText("Sign-off failed.")).toBeDefined();
});

it("says when a claim cannot be loaded", async () => {
  window.location.hash = "#/claims/CLM-9";
  render(<App />);
  expect(
    await screen.findByText("Claim CLM-9 could not be loaded."),
  ).toBeDefined();
});

it("shows the agent's instructions read only", async () => {
  window.location.hash = "#/instructions";
  render(<App />);
  expect(
    await screen.findByText("You are the UnderCover Agent."),
  ).toBeDefined();
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
});

it("moves between pages when the link changes", async () => {
  render(<App />);
  await screen.findByText("CLM-1002");
  window.location.hash = "#/instructions";
  await waitFor(() => {
    expect(
      screen.getByText("Agent instructions", { selector: "h1" }),
    ).toBeDefined();
  });
});
