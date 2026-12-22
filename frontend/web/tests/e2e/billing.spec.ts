import { expect, test } from "@playwright/test";

import { openOrganization, signIn, watchForProblems } from "./helpers";

test("a plan opens only after a confirmed payment, and its seats are a limit", async ({
  page,
  request,
}) => {
  const problems = watchForProblems(page);
  const owner = `billing-${Date.now()}@example.com`;
  const { create, headers } = await openOrganization(request, owner, "Kadamba Traders");
  const before = await (await request.get("/api/v1/billing/subscription", { headers })).json();
  test.skip(before.status === "unlimited", "Start the stack together with compose.e2e.yaml");
  await create("/employees", { full_name: "Ravi Kumar", work_email: "ravi@example.com" });

  await test.step("the price list is public", async () => {
    await page.goto("/pricing");
    await expect(page.getByRole("region", { name: "Professional" })).toContainText("₹299");
    await page.getByLabel("Payment").selectOption("Every year");
    await expect(page.getByRole("region", { name: "Professional" })).toContainText("₹2,990");
    await expect(page.getByRole("region", { name: "Enterprise" })).toContainText("Individual");
  });

  await signIn(page, owner);
  await page.getByRole("link", { name: "Subscription", exact: true }).click();
  const current = page.getByRole("region", { name: "Current plan" });
  await expect(current).toContainText("Trial until");
  await expect(current).toContainText("1 of 25");

  await test.step("the checkout alone changes nothing", async () => {
    await page.getByLabel("Employees").fill("2");
    await page.getByRole("button", { name: "Choose Professional" }).click();
    const cost = page.getByRole("region", { name: "What it costs" });
    await expect(cost).toContainText("₹598 now");
    await cost.getByRole("button", { name: "Continue to payment" }).click();
    await expect(page.getByRole("region", { name: "Open payment" })).toBeVisible();
    await expect(current).toContainText("Trial until");
  });

  await test.step("the page changes by itself after the payment", async () => {
    const opened = page.waitForEvent("popup");
    await page.getByRole("link", { name: "Open the payment page" }).click();
    const payment = await opened;
    await payment.getByRole("button", { name: "Pay with test money" }).click();
    await expect(payment.getByText("Paid with test money")).toBeVisible();
    await payment.close();
    await expect(current).toContainText("Professional", { timeout: 20_000 });
    await expect(current).toContainText("then renewed");
    await expect(current).toContainText("1 of 2");
    await page.reload();
    await expect(page.getByRole("table", { name: "Invoices" })).toContainText("₹598");
  });

  await test.step("a third employee does not fit", async () => {
    const add = (name: string) =>
      request.post("/api/v1/employees", {
        headers,
        data: { full_name: name, work_email: `${name.toLowerCase()}@example.com` },
      });
    expect((await add("Leela")).status()).toBe(201);
    const refused = await add("Asha");
    expect(refused.status()).toBe(409);
    expect((await refused.json()).error.message).toContain("All 2 seats");
  });

  await test.step("a renewal can be cancelled", async () => {
    await page.getByRole("button", { name: "Cancel renewal" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Cancel renewal" }).click();
    await expect(current).toContainText("not renewed after that");
  });
  expect(problems).toEqual([]);
});
