import { type APIRequestContext, expect, test } from "@playwright/test";

// These tests stand in for the queue agent by calling the API through the
// dashboard's proxy, and watch the queue page update without a reload.

async function send(
  request: APIRequestContext,
  method: "post" | "put",
  path: string,
  data: object,
): Promise<{ run_id: number }> {
  const response = await request[method](path, { data });
  expect(response.ok()).toBe(true);
  return (await response.json()) as { run_id: number };
}

test("the queue page shows the agent's to-do list", async ({
  page,
  request,
}) => {
  await page.goto("/");
  const plan = page.locator("section", {
    has: page.getByRole("heading", { name: "Agent's plan" }),
  });
  await expect(plan).toBeVisible();

  const run = await send(request, "post", "/api/runs", { cap: 2 });
  const todos = (first: string) => ({
    items: [
      { text: "Work CLM-1001", status: first },
      { text: "Work CLM-1002", status: "to_do" },
      { text: "Summarize", status: "to_do" },
    ],
  });
  await send(
    request,
    "put",
    `/api/runs/${String(run.run_id)}/todos`,
    todos("to_do"),
  );
  await expect(plan.getByText("Work CLM-1001")).toBeVisible();
  await expect(plan.getByText("To do")).toHaveCount(3);

  await send(
    request,
    "put",
    `/api/runs/${String(run.run_id)}/todos`,
    todos("done"),
  );
  await expect(plan.getByText("Done")).toBeVisible();
  await expect(plan.getByText("To do")).toHaveCount(2);

  await send(request, "post", `/api/runs/${String(run.run_id)}/finish`, {
    summary: "Both claims worked.",
  });
  await expect(plan.getByText("Both claims worked.")).toBeVisible();
});

test("the claim page lists what the agent read", async ({ page, request }) => {
  await page.goto("/claims/CLM-1010");
  const reads = page.locator("section", {
    has: page.getByRole("heading", { name: "What the agent read" }),
  });
  await expect(reads.getByText(/^Nothing yet/)).toBeVisible();

  await send(request, "post", "/api/claims/CLM-1010/start", {
    thread_id: "e2e-3",
  });
  for (const content of ["Wording 3. Trip Delay", "Manual 9. Repeat claims"]) {
    await send(request, "post", "/api/claims/CLM-1010/steps", {
      kind: "read",
      content,
    });
  }
  await expect(reads.getByRole("listitem")).toHaveText([
    "Wording 3. Trip Delay",
    "Manual 9. Repeat claims",
  ]);
});
