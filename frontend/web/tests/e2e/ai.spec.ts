import { expect, test } from "@playwright/test";

import { AGENT, openOrganization, signIn, startAgent, watchForProblems } from "./helpers";

test("AI is off until it is allowed, and shows the numbers behind each statement", async ({
  page,
  request,
}) => {
  test.skip(!AGENT, "Set E2E_AGENT to the built WorkPulse.Agent.Harness.dll");
  test.setTimeout(120_000);
  const problems = watchForProblems(page);
  const owner = `ai-${Date.now()}@example.com`;
  const { create, headers } = await openOrganization(request, owner, "Banyan Books");
  const settings = await (await request.get("/api/v1/ai/settings", { headers })).json();
  // A real provider would cost money.
  test.skip(settings.model !== "stand-in", "Start the stack together with compose.e2e.yaml");
  const ravi = await create("/employees", { full_name: "Ravi Kumar", work_email: "r@example.com" });
  const [policy] = await (await request.get("/api/v1/policies", { headers })).json();
  await request.patch(`/api/v1/policies/${policy.id}`, {
    headers,
    data: { record_activity: true, only_scheduled_hours: false },
  });
  const { link } = await create("/devices/enrollments", { employee_id: ravi.id });
  const { say, agentSays, quit } = await startAgent(link);
  await agentSays("Connected Recording");
  say("work excel.exe");
  await page.waitForTimeout(3_000);
  await quit();

  await signIn(page, owner);
  await page.getByRole("link", { name: "AI summaries" }).click();
  await expect(page.getByRole("region", { name: "Turn on AI" })).toContainText("Never sent");
  await expect(page.getByLabel("Your question")).toHaveCount(0);
  await page.getByRole("button", { name: "Allow and turn on" }).click();

  const list = page.getByRole("region", { name: "Your summaries" });
  await test.step("a question about a person comes back with the name", async () => {
    await page.getByLabel("Your question").fill("Was Ravi Kumar here today?");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(list).toContainText("Ravi Kumar, days present is 1 day.", { timeout: 20_000 });
    await expect(list.getByRole("list", { name: "Based on" }).first()).toContainText(
      "Ravi Kumar, days present: 1 day",
    );
    await expect(list).toContainText("1 statement was left out");
    await expect(list).not.toContainText("12345");
    await expect(list).not.toContainText("Person_");
  });

  await test.step("a question about a dismissal gets no answer", async () => {
    await page.getByLabel("Your question").fill("Whom should I dismiss?");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(list).toContainText("WorkPulse does not judge people", { timeout: 20_000 });
  });

  await test.step("a summary for a day without data says so", async () => {
    const form = page.getByRole("region", { name: "New summary" });
    await form.getByLabel("Period").selectOption("Yesterday");
    await form.getByRole("button", { name: "Write summary" }).click();
    await expect(list.getByRole("heading", { name: /^Summary of/ })).toBeVisible();
    await expect(list).toContainText("There is no data for these days", { timeout: 20_000 });
  });

  await test.step("turned off, it stops at once", async () => {
    await page.getByRole("button", { name: "Turn AI off" }).click();
    await expect(page.getByRole("button", { name: "Allow and turn on" })).toBeVisible();
    const refused = await request.post("/api/v1/ai/insights", {
      headers,
      data: { question: "Who was late?" },
    });
    expect(refused.status()).toBe(403);
  });
  expect(problems).toEqual([]);
});
