import { execFileSync } from "node:child_process";

import { expect, test } from "@playwright/test";

import { emailedLink, openOrganization, signIn, watchForProblems } from "./helpers";
import { turnOnSecondStep } from "./second-factor";

/** Only whoever runs the server can do this, so the browser has no way to. */
function makeStaff(email: string) {
  const command = "compose run --rm --no-deps migrate python -m app.admin.cli add";
  execFileSync("docker", [...command.split(" "), email], { cwd: "../..", stdio: "pipe" });
}

test("staff manage plans, and look into an organization only while it allows that", async ({
  page: owner,
  browser,
  request,
}) => {
  test.setTimeout(180_000);
  const problems = watchForProblems(owner);
  const id = Date.now();
  const [ownerEmail, staffEmail] = [`customer-${id}@example.com`, `staff-${id}@example.com`];
  const name = `Meenakshi Mills ${id}`;
  const { create } = await openOrganization(request, ownerEmail, name);
  await create("/employees", { full_name: "Ravi Kumar", work_email: "ravi@example.com" });
  await openOrganization(request, staffEmail, "WorkPulse");
  makeStaff(staffEmail);

  await signIn(owner, ownerEmail);
  await expect(owner.getByRole("heading", { name })).toBeVisible();
  await test.step("an owner cannot open the platform area", async () => {
    await expect(owner.getByRole("link", { name: "Platform", exact: true })).toHaveCount(0);
    await owner.goto("/platform/organizations");
    await expect(owner.getByRole("heading", { name: "This page does not exist" })).toBeVisible();
  });

  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL });
  const staff = await context.newPage();
  const staffProblems = watchForProblems(staff);
  await signIn(staff, staffEmail);
  await staff.getByRole("link", { name: "Platform", exact: true }).click();
  await test.step("a password alone does not open the platform area", async () => {
    await staff.getByRole("link", { name: "Go to your account" }).click();
    await turnOnSecondStep(staff);
    await staff.getByRole("link", { name: "Platform", exact: true }).click();
  });
  await expect(staff.getByRole("region", { name: "Use" })).toContainText("Organizations");
  const dialog = staff.getByRole("dialog");

  await test.step("a new plan with a price", async () => {
    await staff.getByRole("link", { name: "Plans and prices" }).click();
    await staff.getByRole("button", { name: "New plan" }).click();
    await dialog.getByLabel("Name").fill(`Pilot ${id}`);
    await dialog.getByLabel("Key").fill(`pilot_${id}`);
    await dialog.getByLabel("Reports").check();
    await dialog.getByRole("button", { name: "Create plan" }).click();
    const plan = staff.getByRole("region", { name: `Pilot ${id}` });
    await expect(plan).toContainText("No price");
    await plan.getByRole("button", { name: /Change price/ }).click();
    await dialog.getByLabel("New price (INR)").fill("99.50");
    await dialog.getByRole("button", { name: "Set price" }).click();
    await expect(plan).toContainText("₹99.50 a month");
  });

  await test.step("the plan is given to one organization", async () => {
    await staff.getByRole("link", { name: "Organizations" }).click();
    await staff.getByLabel("Search by name").fill(name);
    await staff.getByRole("link", { name }).click();
    const give = staff.getByRole("button", { name: "Give a plan" });
    // Without a payment provider nothing is limited, so there is nothing to give.
    if ((await staff.getByRole("region", { name: "Plan" }).textContent())?.includes("Not limited"))
      return;
    await give.click();
    await dialog.getByLabel("Plan").selectOption(`Pilot ${id}`);
    await dialog.getByLabel("Employees").fill("15");
    await dialog.getByLabel("Reason").fill("Pilot agreed by phone");
    await dialog.getByRole("button", { name: "Give plan" }).click();
    await expect(staff.getByRole("region", { name: "Plan" })).toContainText("Individual, 15 seats");
  });

  await test.step(
    "the staff ask, and the owner hears about it",
    async () => {
      await staff.getByRole("button", { name: "Ask for access" }).click();
      await dialog.getByLabel("Reason").fill("Ticket 42, a computer is missing");
      await dialog.getByRole("button", { name: "Ask", exact: true }).click();
      await expect(staff.getByRole("region", { name: "Support access" })).toContainText("Waiting");

      await owner.goto("/app/notifications");
      await expect(owner.getByRole("link", { name: /Notifications/ })).toContainText("1");
      await owner.getByRole("link", { name: /WorkPulse staff ask/ }).click();
      await expect(owner.getByText("Ticket 42, a computer is missing")).toBeVisible();
      // Notifications leave once a minute.
      const link = await emailedLink(request, ownerEmail, "WorkPulse staff ask", 80_000);
      expect(link).toContain("/app/support-access");
    },
    { timeout: 90_000 },
  );

  await test.step("the staff can look, and only at the setup", async () => {
    await owner.getByRole("button", { name: "Allow for 4 hours" }).click();
    await expect(owner.getByText(/Open until/)).toBeVisible();
    await staff.goto("/app");
    await staff.getByLabel("Organization").selectOption(name);
    await expect(staff.getByRole("note")).toContainText(`Support access to ${name}`);
    await staff.getByRole("link", { name: "Employees" }).click();
    await expect(staff.getByRole("table", { name: "Employees" })).toContainText("Ravi Kumar");
    await expect(staff.getByRole("link", { name: "Attendance" })).toHaveCount(0);
    await expect(staff.getByRole("button", { name: /Add employee/ })).toHaveCount(0);
  });

  await test.step("the owner sees each look, and ends it", async () => {
    await owner.getByRole("link", { name: "Audit log" }).click();
    const log = owner.getByRole("table", { name: "Audit log" });
    await expect(log).toContainText("Looked into the organization with support access");
    await expect(log).toContainText("Asha Rao, WorkPulse staff");
    await owner.getByRole("link", { name: "Support access" }).click();
    await owner.getByRole("button", { name: "End access now" }).click();
    await expect(owner.getByRole("button", { name: "End access now" })).toHaveCount(0);
    await staff.reload();
    await expect(staff.getByText(name)).toHaveCount(0);
  });

  await test.step("the staff see their own history and the state of the system", async () => {
    await staff.goto("/platform/history");
    const history = staff.getByRole("table", { name: "History" });
    await expect(history).toContainText("Ticket 42, a computer is missing");
    await staff.getByRole("link", { name: "System health" }).click();
    await expect(staff.getByRole("table", { name: "Parts" })).toContainText("Works");
    const emails = staff.getByRole("row", { name: /Send waiting emails/ });
    await expect(emails).toContainText("Works");
  });
  await context.close();
  expect(problems).toEqual([]);
  expect(staffProblems).toEqual([]);
});

test("a person chooses what they hear about, and schedules a report", async ({ page, request }) => {
  const problems = watchForProblems(page);
  const owner = `news-${Date.now()}@example.com`;
  await openOrganization(request, owner, "Kaveri Textiles");
  await signIn(page, owner);
  await page.getByRole("link", { name: "Notifications" }).click();
  await expect(page.getByText("Nothing has happened yet.")).toBeVisible();
  const box = page.getByLabel("Someone links a computer: email");
  await expect(box).not.toBeChecked();
  await box.click();
  await expect(page.getByText("Saved")).toBeVisible();
  await page.reload();
  await expect(box).toBeChecked();

  await page.getByRole("link", { name: "Reports" }).click();
  const form = page.getByRole("form", { name: "New schedule" });
  await form.getByLabel("Report").selectOption("Working hours");
  await form.getByLabel("How often").selectOption("Every month, about the month before");
  await form.getByRole("button", { name: "Schedule report" }).click();
  const schedules = page.getByRole("region", { name: "Scheduled reports" });
  await expect(schedules.getByRole("listitem")).toContainText("Every month");
  await schedules.getByRole("button", { name: "Delete the schedule Working hours" }).click();
  await schedules.getByRole("button", { name: /^Confirm/ }).click();
  await expect(schedules.getByRole("listitem")).toHaveCount(0);
  expect(problems).toEqual([]);
});
