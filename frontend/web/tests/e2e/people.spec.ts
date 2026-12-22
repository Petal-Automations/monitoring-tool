import { expect, test, type Page } from "@playwright/test";

import { emailedLink, PASSWORD, registerOwner, signIn, watchForProblems } from "./helpers";

const stamp = Date.now();
const owner = `boss-${stamp}@example.com`;
const lead = `lead-${stamp}@example.com`;
const agent = `agent-${stamp}@example.com`;

async function addEmployee(page: Page, name: string, email: string, team?: string) {
  await page.getByRole("button", { name: "Add employee" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Full name").fill(name);
  await dialog.getByLabel("Work email").fill(email);
  if (team) await dialog.getByLabel("Team").selectOption({ label: team });
  await dialog.getByRole("button", { name: "Add employee" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("row", { name: new RegExp(name) })).toBeVisible();
}

async function invite(page: Page, name: string, role?: string) {
  await page.getByRole("button", { name: `Invite ${name}` }).click();
  const dialog = page.getByRole("dialog");
  if (role) await dialog.getByLabel("Role").selectOption({ label: role });
  await dialog.getByRole("button", { name: "Send invitation" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("row", { name: new RegExp(name) })).toContainText("Invited");
}

test("an owner builds teams, and each invited person sees only their part", async ({
  page,
  browser,
  request,
}) => {
  test.setTimeout(90_000);
  const problems = watchForProblems(page);
  await registerOwner(request, owner, "Lotus Support");
  await signIn(page, owner);

  await test.step("add employees, and a team with a lead", async () => {
    await page.getByRole("link", { name: "Employees" }).click();
    await addEmployee(page, "Leela Nair", lead);
    await page.getByRole("link", { name: "Teams", exact: true }).click();
    await page.getByRole("button", { name: "Add department" }).click();
    await page.getByRole("dialog").getByLabel("Name").fill("Support");
    await page.getByRole("dialog").getByRole("button", { name: "Add department" }).click();
    await expect(page.getByRole("region", { name: "Departments" })).toContainText("Support");

    await page.getByRole("button", { name: "Add team" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name").fill("Tier 1");
    await dialog.getByLabel("Department").selectOption({ label: "Support" });
    await dialog.getByLabel("Team leads").fill("leela");
    await dialog.getByRole("button", { name: "Add Leela Nair" }).click();
    await dialog.getByRole("button", { name: "Add team" }).click();
    await expect(page.getByText("Support · 0 people · led by Leela Nair")).toBeVisible();
  });

  await test.step("create a night shift and make it the default", async () => {
    await page.getByRole("link", { name: "Schedules" }).click();
    await page.getByRole("button", { name: "Add schedule" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name").fill("Night");
    for (const day of ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]) {
      await dialog.getByLabel(`${day} start`).fill("22:00");
      await dialog.getByLabel(`${day} end`).fill("06:00");
    }
    await dialog.getByRole("button", { name: "Add schedule" }).click();
    await expect(page.getByText("22:00 to 06:00 next day, 60 min break").first()).toBeVisible();
    await page.getByRole("button", { name: "Make Night the default" }).click();
    await expect(page.getByRole("button", { name: "Delete Standard week" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Delete Night" })).toBeHidden();
  });

  await test.step("invite the lead and an agent", async () => {
    await page.getByRole("link", { name: "Employees" }).click();
    await addEmployee(page, "Ravi Kumar", agent, "Tier 1");
    await invite(page, "Leela Nair", "Team Manager");
    await invite(page, "Ravi Kumar");
  });

  async function join(email: string) {
    const context = await browser.newContext();
    const theirs = await context.newPage();
    const theirProblems = watchForProblems(theirs);
    await theirs.goto(await emailedLink(request, email, "Join Lotus Support on WorkPulse AI"));
    await expect(theirs.getByRole("heading", { name: "Join Lotus Support" })).toBeVisible();
    await theirs.getByLabel("Choose a password").fill(PASSWORD);
    await theirs.getByRole("button", { name: "Join organization" }).click();
    await expect(theirs.getByRole("heading", { name: "You have joined" })).toBeVisible();
    await signIn(theirs, email);
    return { theirs, theirProblems, close: () => context.close() };
  }

  await test.step("the agent sees only their own page", async () => {
    const { theirs, theirProblems, close } = await join(agent);
    await expect(theirs.getByRole("heading", { name: "Ravi Kumar" })).toBeVisible();
    await expect(theirs).toHaveURL(/\/app\/me$/);
    await expect(theirs.getByRole("heading", { name: "Monitoring is off" })).toBeVisible();
    await expect(theirs.getByRole("definition").filter({ hasText: "Leela Nair" })).toBeVisible();
    await expect(theirs.getByRole("heading", { name: "Night" })).toBeVisible();
    await expect(theirs.getByRole("link", { name: "Employees" })).toBeHidden();
    await theirs.goto("/app/employees");
    await expect(theirs.getByText("You do not have access to this page")).toBeVisible();
    expect(theirProblems).toEqual([]);
    await close();
  });

  await test.step("the lead sees the team, but not people outside it", async () => {
    const { theirs, theirProblems, close } = await join(lead);
    await theirs.getByRole("link", { name: "Employees" }).click();
    await expect(theirs.getByRole("cell", { name: /Ravi Kumar/ })).toBeVisible();
    await expect(theirs.getByRole("cell", { name: /Leela Nair/ })).toBeHidden();
    await expect(theirs.getByRole("button", { name: "Add employee" })).toBeHidden();
    expect(theirProblems).toEqual([]);
    await close();
  });

  await test.step("deactivating the agent ends their access", async () => {
    await page.reload();
    await expect(page.getByRole("row", { name: /Ravi Kumar/ })).toContainText("Can sign in");
    await page.getByRole("button", { name: "Edit Ravi Kumar" }).click();
    await page.getByRole("button", { name: "Deactivate…" }).click();
    await page.getByRole("button", { name: "Deactivate employee" }).click();
    await expect(page.getByRole("row", { name: /Ravi Kumar/ })).toBeHidden();

    const context = await browser.newContext();
    const theirs = await context.newPage();
    await signIn(theirs, agent);
    await expect(
      theirs.getByRole("heading", { name: "You are not in an organization" }),
    ).toBeVisible();
    await context.close();
  });

  expect(problems).toEqual([]);
});
