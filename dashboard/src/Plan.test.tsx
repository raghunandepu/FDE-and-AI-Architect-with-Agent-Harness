import { act, cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import type { Run, Step } from "./api";
import { claim, history, policy, stubApi, summary } from "./testing";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const run: Run = {
  run_id: 3,
  started_at: "2026-12-06T10:00:00+00:00",
  cap: 5,
  summary: null,
  finished_at: null,
  todos: [
    { text: "Work CLM-1001", status: "done" },
    { text: "Work CLM-1002", status: "in_progress" },
    { text: "Work CLM-1003", status: "to_do" },
    { text: "Work CLM-1004", status: "left_for_handler" },
  ],
};

function renderQueue(routes: Record<string, unknown>) {
  const fetchMock = stubApi({ "GET /api/claims": [summary], ...routes });
  render(
    <MemoryRouter initialEntries={["/"]}>
      <App />
    </MemoryRouter>,
  );
  return fetchMock;
}

async function planPanel() {
  const heading = await screen.findByRole("heading", { name: "Agent's plan" });
  const panel = heading.closest("section");
  if (!panel) throw new Error("The plan heading has no panel");
  return within(panel);
}

it("shows each to-do item with its status", async () => {
  renderQueue({ "GET /api/runs/latest": run });
  const panel = await planPanel();
  expect(await panel.findByText("Work CLM-1001")).toBeDefined();
  expect(panel.getByText("Done")).toBeDefined();
  expect(panel.getByText("In progress")).toBeDefined();
  expect(panel.getByText("To do")).toBeDefined();
  expect(panel.getByText("Left for a handler")).toBeDefined();
  expect(panel.getByText(/up to/).textContent).toBe("Run 3, up to 5 claims");
});

it("says when there has been no run", async () => {
  renderQueue({});
  const panel = await planPanel();
  expect(await panel.findByText(/No run yet/)).toBeDefined();
});

it("says when the agent has not made its plan", async () => {
  renderQueue({ "GET /api/runs/latest": { ...run, todos: [] } });
  const panel = await planPanel();
  expect(await panel.findByText(/not made its plan/)).toBeDefined();
});

it("shows the summary of a finished run", async () => {
  renderQueue({
    "GET /api/runs/latest": {
      ...run,
      summary: "Two approved, one referred.",
      finished_at: "2026-12-06T10:05:00+00:00",
    },
  });
  const panel = await planPanel();
  expect(await panel.findByText("Two approved, one referred.")).toBeDefined();
  expect(panel.getByText(/finished/)).toBeDefined();
});

it("shows an error loading the plan", async () => {
  stubApi({ "GET /api/claims": [summary] });
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) =>
      Promise.resolve(
        path === "/api/claims"
          ? Response.json([summary])
          : Response.json({ detail: "Server error" }, { status: 500 }),
      ),
    ),
  );
  render(
    <MemoryRouter initialEntries={["/"]}>
      <App />
    </MemoryRouter>,
  );
  const panel = await planPanel();
  expect((await panel.findByRole("alert")).textContent).toBe("Server error");
});

it("refreshes the plan every two seconds", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  let current = run;
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) =>
      Promise.resolve(
        Response.json(path === "/api/claims" ? [summary] : current),
      ),
    ),
  );
  render(
    <MemoryRouter initialEntries={["/"]}>
      <App />
    </MemoryRouter>,
  );
  const panel = await planPanel();
  expect(await panel.findByText("Work CLM-1003")).toBeDefined();
  expect(panel.getAllByText("To do")).toHaveLength(1);

  current = {
    ...run,
    todos: run.todos.map((todo) => ({ ...todo, status: "done" as const })),
  };
  await act(() => vi.advanceTimersByTimeAsync(2100));
  expect(panel.getAllByText("Done")).toHaveLength(4);
});

it("lists what the agent read on a claim", async () => {
  const steps: Step[] = [
    {
      step_id: 1,
      thread_id: "t",
      kind: "read",
      content: "Wording 5. Baggage and Personal Effects",
      created_at: "2026-12-06T10:00:00+00:00",
    },
    {
      step_id: 2,
      thread_id: "t",
      kind: "read",
      content: "Manual 9. Repeat claims",
      created_at: "2026-12-06T10:00:01+00:00",
    },
  ];
  stubApi({
    "GET /api/claims/CLM-1002": claim,
    "GET /api/claims/CLM-1002/steps": steps,
    "GET /api/policies/POL-2002": policy,
    "GET /api/customers/CUS-3002/claims": history,
  });
  render(
    <MemoryRouter initialEntries={["/claims/CLM-1002"]}>
      <App />
    </MemoryRouter>,
  );
  const heading = await screen.findByRole("heading", {
    name: "What the agent read",
  });
  const section = heading.closest("section");
  if (!section) throw new Error("The heading has no panel");
  const panel = within(section);
  expect(await panel.findAllByRole("listitem")).toHaveLength(2);
  expect(panel.getByText("Manual 9. Repeat claims")).toBeDefined();
});

it("says when the agent has read nothing yet", async () => {
  stubApi({
    "GET /api/claims/CLM-1002": claim,
    "GET /api/claims/CLM-1002/steps": [],
    "GET /api/policies/POL-2002": policy,
    "GET /api/customers/CUS-3002/claims": history,
  });
  render(
    <MemoryRouter initialEntries={["/claims/CLM-1002"]}>
      <App />
    </MemoryRouter>,
  );
  expect(await screen.findByText(/^Nothing yet/)).toBeDefined();
});
