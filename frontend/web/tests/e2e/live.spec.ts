import { readFile } from "node:fs/promises";

import { expect, test } from "@playwright/test";

import {
  AGENT,
  joinAsEmployee,
  openOrganization,
  signIn,
  startAgent,
  watchForProblems,
} from "./helpers";

test("a change on a computer appears on the live page by itself", async ({
  page,
  request,
  browser,
}) => {
  test.skip(!AGENT, "Set E2E_AGENT to the built WorkPulse.Agent.Harness.dll");
  test.setTimeout(120_000);
  const problems = watchForProblems(page);
  const owner = `live-${Date.now()}@example.com`;
  const organization = await openOrganization(request, owner, "Lotus Support");
  const { headers, create } = organization;
  const team = await create("/teams", { name: "Tier 1" });
  const department = await create("/departments", { name: "Support" });
  const email = `ravi-live-${Date.now()}@example.com`;
  const ravi = await create("/employees", {
    full_name: "Ravi Kumar",
    work_email: email,
    team_id: team.id,
    department_id: department.id,
  });
  await create("/employees", { full_name: "Meera Iyer", work_email: `meera-${email}` });
  const policies = await (await request.get("/api/v1/policies", { headers })).json();
  const changed = await request.patch(`/api/v1/policies/${policies[0].id}`, {
    headers,
    data: { record_activity: true, record_applications: true, record_websites: true },
  });
  expect(changed.ok(), await changed.text()).toBe(true);

  await signIn(page, owner);
  await page.getByRole("link", { name: "Live", exact: true }).click();
  await expect(page.getByText("Changes appear within seconds")).toBeVisible();
  const row = page.getByRole("row", { name: /Ravi Kumar/ });
  await expect(row).toContainText("no computer linked");

  // The page asks by itself only every 30 seconds, so these come over the live connection.
  const soon = { timeout: 8_000 };
  const { link } = await create("/devices/enrollments", { employee_id: ravi.id });
  const { say, agentSays, quit } = await startAgent(link);
  await expect(row).toContainText("Idle", soon);
  await agentSays("Connected Recording");
  say("work excel.exe docs.example");
  await expect(row).toContainText("Active", soon);
  await expect(row).toContainText("excel.exe docs.example", soon);
  say("break");
  await expect(row).toContainText("On a break", soon);
  await expect(row).not.toContainText("excel.exe");
  say("back");
  say("idle");
  await expect(row).toContainText("Idle", soon);

  await test.step("filters", async () => {
    await page.getByRole("button", { name: /^Not connected/ }).click();
    await expect(row).toHaveCount(0);
    await expect(page.getByRole("row", { name: /Meera Iyer/ })).toBeVisible();
    await page.getByRole("button", { name: /^Not connected/ }).click();
    await page.getByLabel("Team").selectOption("Tier 1");
    await page.getByLabel("Department").selectOption("Support");
    await expect(page.getByRole("row", { name: /Meera Iyer/ })).toHaveCount(0);
    await expect(row).toBeVisible();
  });

  await test.step("details of one person", async () => {
    await row.getByRole("link", { name: "Ravi Kumar" }).click();
    await expect(page.getByRole("heading", { name: "Ravi Kumar" })).toBeVisible();
    await expect(page.getByRole("region", { name: "Right now" })).toContainText("Idle");
    await expect(page.getByRole("region", { name: "Programs", exact: true }).last()).toContainText(
      "excel.exe",
    );
    await expect(page.getByRole("table", { name: "Computers" })).toContainText("TEST-PC");
    await expect(page.getByRole("table", { name: "Changes" })).toContainText("Added an employee");
    await page.getByRole("link", { name: "Overview" }).click();
    await expect(page.getByRole("heading", { name: "Now", exact: true })).toBeVisible();
    await page.getByRole("link", { name: "Live", exact: true }).click();
    await expect(page.getByText("Changes appear within seconds")).toBeVisible();
  });

  await test.step("the employee sees the same and can take the data along", async () => {
    await joinAsEmployee(request, organization, ravi.id, email);
    const own = await (await browser.newContext()).newPage();
    await signIn(own, email);
    await expect(own.getByRole("region", { name: "Right now" })).toContainText("Idle");
    await expect(own.getByRole("link", { name: "Live", exact: true })).toHaveCount(0);
    const waiting = own.waitForEvent("download");
    await own.getByRole("button", { name: "Download" }).click();
    const data = JSON.parse(await readFile(await (await waiting).path(), "utf8"));
    expect(data.full_name).toBe("Ravi Kumar");
    expect(data.usage.map((entry: { name: string }) => entry.name)).toContain("docs.example");
    await own.context().close();
  });

  await quit();
  await expect(row).toContainText("Not connected", soon);
  expect(problems).toEqual([]);

  await test.step("a lost connection is not hidden", async () => {
    await page.context().setOffline(true);
    await expect(page.getByText("The live connection is lost")).toBeVisible();
    await expect(row).toBeVisible();
    await page.context().setOffline(false);
    await expect(page.getByText("Changes appear within seconds")).toBeVisible();
    await expect(page.getByText("The live connection is lost")).toHaveCount(0);
  });
});
