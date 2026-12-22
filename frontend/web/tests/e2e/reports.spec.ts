import { readFile } from "node:fs/promises";

import { expect, test } from "@playwright/test";

import { AGENT, openOrganization, signIn, startAgent, watchForProblems } from "./helpers";

test("from recorded time to categories, analytics and a report", async ({ page, request }) => {
  test.skip(!AGENT, "Set E2E_AGENT to the built WorkPulse.Agent.Harness.dll");
  test.setTimeout(120_000);
  const problems = watchForProblems(page);
  const owner = `reports-${Date.now()}@example.com`;
  const { create, headers } = await openOrganization(request, owner, "Banyan Retail");
  const team = await create("/teams", { name: "Billing" });
  const ravi = await create("/employees", {
    full_name: "Ravi Kumar",
    work_email: "r@example.com",
    team_id: team.id,
  });
  const [policy] = await (await request.get("/api/v1/policies", { headers })).json();
  await request.patch(`/api/v1/policies/${policy.id}`, {
    headers,
    data: {
      record_activity: true,
      record_applications: true,
      record_websites: true,
      only_scheduled_hours: false,
    },
  });
  const { link } = await create("/devices/enrollments", { employee_id: ravi.id });
  const { say, agentSays, quit } = await startAgent(link);
  await agentSays("Connected Recording");
  for (const command of ["work excel.exe", "work msedge.exe docs.shop.example", "idle"]) {
    say(command);
    await page.waitForTimeout(3_000);
  }
  await quit();
  const today = new Date().toISOString().slice(0, 10);
  const chooseToday = async (heading: string) => {
    // Every page here has the same fields, so wait until the old page is gone.
    await expect(page.getByRole("heading", { name: heading, level: 1 })).toBeVisible();
    await page.getByLabel("Period").selectOption("Other days");
    await page.getByLabel("Last day").fill(today);
    await page.getByLabel("First day").fill(today);
  };

  await signIn(page, owner);
  await test.step("the organization decides what counts as work", async () => {
    await page.getByRole("link", { name: "Activity", exact: true }).click();
    await chooseToday("Activity");
    const categories = page.getByRole("region", { name: "Categories" });
    await expect(categories.getByRole("listitem")).toHaveCount(1);
    await page.getByLabel("Category of excel.exe").selectOption("Administration");
    await expect(categories).toContainText("Administration");

    await page.getByRole("button", { name: "Edit categories" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("New category").fill("Suppliers");
    await dialog.getByRole("button", { name: "Add category" }).click();
    await expect(dialog.getByLabel("Meaning of Suppliers")).toBeVisible();
    await dialog.getByLabel("Category", { exact: true }).selectOption("Suppliers");
    await dialog.getByLabel("Name", { exact: true }).fill("Shop.example");
    await dialog.getByRole("button", { name: "Add", exact: true }).click();
    await expect(dialog.getByRole("button", { name: "Remove shop.example" })).toBeVisible();
    await dialog.getByRole("button", { name: "Close" }).click();
    // The rule for the domain covers its subdomain.
    await expect(page.getByLabel("Category of docs.shop.example")).toHaveValue(/.+/);
    await expect(categories).toContainText("Suppliers");
  });

  await test.step("analytics show the same day", async () => {
    await page.getByRole("link", { name: "Analytics" }).click();
    await chooseToday("Analytics");
    await expect(page.getByRole("region", { name: "Summary" })).toContainText("100%");
    await page.getByText("Show as a table").last().click();
    await expect(page.getByRole("region", { name: "Attendance" }).getByRole("row")).toHaveCount(2);
    await expect(page.getByRole("row", { name: /Billing/ })).toContainText("1 person");
    await page.getByLabel("Compare").selectOption("Employees");
    await expect(page.getByRole("link", { name: "Ravi Kumar" })).toBeVisible();
  });

  await test.step("reports are made in the background and downloaded", async () => {
    await page.getByRole("link", { name: "Download a report" }).click();
    await page
      .getByRole("region", { name: "New report" })
      .getByLabel("Report", { exact: true })
      .selectOption("Programs");
    await chooseToday("Reports");
    await page.getByRole("button", { name: "Make report" }).click();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Download Programs" }).click();
    const file = await download;
    expect(file.suggestedFilename()).toBe(`workpulse_applications_${today}_${today}.csv`);
    expect(await readFile(await file.path(), "utf8")).toMatch(/excel\.exe,Administration,0\.00/);

    await page
      .getByRole("region", { name: "New report" })
      .getByLabel("Report", { exact: true })
      .selectOption("Attendance");
    await page.getByRole("region", { name: "New report" }).getByLabel("File").selectOption("pdf");
    await page.getByRole("button", { name: "Make report" }).click();
    const second = page.waitForEvent("download");
    await page.getByRole("button", { name: "Download Attendance" }).click();
    const pdf = await readFile(await (await second).path());
    expect(pdf.subarray(0, 5).toString()).toBe("%PDF-");
    await page.getByRole("button", { name: "Delete Attendance" }).click();
    await page.getByRole("button", { name: "Confirm: Delete Attendance" }).click();
    await expect(page.getByRole("button", { name: "Download Attendance" })).toBeHidden();
  });

  expect(problems).toEqual([]);
});
