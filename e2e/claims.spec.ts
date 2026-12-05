import { expect, test, type APIRequestContext } from "@playwright/test";

const decision = (payout: number) => ({
  outcome: "approve",
  payout,
  reason: "The wording covers this loss.",
  policy_section: "Section 5, Baggage and Personal Effects",
  calculation: "1300 - 50 = 1250",
});

async function decide(request: APIRequestContext, payout: number) {
  await request.post("/api/claims/CLM-1002/start");
  await request.post("/api/claims/CLM-1002/events", {
    data: { kind: "tool_call", text: "get_claim: CLM-1002" },
  });
  await request.post("/api/claims/CLM-1002/decision", {
    data: decision(payout),
  });
}

test.beforeEach(async ({ request }) => {
  await request.post("/api/reset");
});

test("the queue shows every claim with its status", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("link", { name: /^CLM-/ })).toHaveCount(25);
  await expect(page.locator(".count.waiting")).toContainText("25");
});

test("a claim opens with its story and documents", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "CLM-1001" }).click();
  await expect(page.getByText("canceled by Meridian Air")).toBeVisible();
  await expect(page.getByText("Hotel receipt")).toBeVisible();
  await expect(page.getByText("No decision yet.")).toBeVisible();
});

test("the agent's instructions are read only", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Agent instructions" }).click();
  await expect(page.getByText("You are the UnderCover Agent")).toBeVisible();
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await expect(page.getByRole("button")).toHaveCount(0);
});

test("a payout of $1,000 or less needs no sign-off", async ({
  page,
  request,
}) => {
  await decide(request, 900);
  await page.goto("/#/claims/CLM-1002");
  await expect(page.getByText("Decided", { exact: true })).toBeVisible();
  await expect(page.getByRole("button")).toHaveCount(0);
});

test("a handler signs off a payout over $1,000", async ({ page, request }) => {
  await decide(request, 1250);
  await page.goto("/#/claims/CLM-1002");
  await expect(page.getByText("Waiting for sign-off").first()).toBeVisible();
  await expect(page.getByText("get_claim: CLM-1002")).toBeVisible();

  const blocked = await request.post("/api/claims/CLM-1002/pay", {
    data: { amount: 1250 },
  });
  expect(blocked.status()).toBe(409);

  await page.getByRole("combobox").selectOption({ label: "Dana Whitfield" });
  await page.getByRole("button", { name: "Sign off and pay" }).click();
  await expect(page.getByText("Signed off by Dana Whitfield.")).toBeVisible();
  await expect(page.getByText("Paid $1,250.00.")).toBeVisible();
  await expect(page.getByText("Decided", { exact: true })).toBeVisible();
});
