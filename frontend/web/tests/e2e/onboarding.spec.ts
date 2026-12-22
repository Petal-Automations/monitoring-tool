import { expect, test } from "@playwright/test";

import { emailedLink, signIn, watchForProblems, PASSWORD } from "./helpers";

const NEW_PASSWORD = "Entirely-New-Phrase-77";
const email = `owner-${Date.now()}@example.com`;

test("an owner registers, configures the organization and recovers the account", async ({
  page,
  context,
  request,
}) => {
  const problems = watchForProblems(page);

  await test.step("register, with verification required before sign-in", async () => {
    await page.goto("/");
    await page.getByRole("link", { name: "Create your organization" }).click();
    await page.getByRole("button", { name: "Create organization" }).click();
    await expect(page.getByText("Use at least 12 characters")).toBeVisible();
    await page.getByLabel("Organization name").fill("Lotus Support");
    await page.getByLabel("Your name").fill("Asha Rao");
    await page.getByLabel("Work email").fill(email);
    await page.getByLabel("Password").fill("password123456");
    await page.getByRole("button", { name: "Create organization" }).click();
    await expect(page.getByText(/too easy to guess/)).toBeVisible();
    await page.getByLabel("Password").fill(PASSWORD);
    await page.getByRole("button", { name: "Create organization" }).click();
    await expect(page.getByRole("heading", { name: "Check your inbox" })).toBeVisible();

    await signIn(page, email, PASSWORD);
    await expect(page.getByText("Verify your email address first")).toBeVisible();
  });

  await test.step("verify and sign in", async () => {
    await page.goto(await emailedLink(request, email, "Verify your email address"));
    await page.getByRole("button", { name: "Verify my email address" }).click();
    await page.getByRole("link", { name: "Sign in" }).click();
    await signIn(page, email, "Wrong-Password-123");
    await expect(page.getByText("The email or password is not correct.")).toBeVisible();
    await signIn(page, email, PASSWORD);
    await expect(page.getByRole("heading", { name: "Lotus Support" })).toBeVisible();
    await expect(page.getByText("Not in yet")).toBeVisible();
  });

  await test.step("the session survives reloads in several tabs at once", async () => {
    const tabs = await Promise.all([context.newPage(), context.newPage(), context.newPage()]);
    await Promise.all(tabs.map((tab) => tab.goto("/app")));
    await Promise.all([page, ...tabs].map((tab) => tab.reload()));
    for (const tab of [page, ...tabs])
      await expect(tab.getByRole("heading", { name: "Lotus Support" })).toBeVisible();
    await Promise.all(tabs.map((tab) => tab.close()));
  });

  await test.step("change settings and find the change in the audit log", async () => {
    await page.getByRole("link", { name: "Organization" }).click();
    await page.getByLabel("Time zone").selectOption("Asia/Kolkata");
    await page.getByLabel("Privacy contact").fill("privacy@example.com");
    await page.getByRole("button", { name: "Save settings" }).click();
    await expect(page.getByText("Settings saved")).toBeVisible();
    await page.getByRole("link", { name: "Audit log" }).click();
    await expect(
      page.getByText("privacy contact email: not set to privacy@example.com"),
    ).toBeVisible();
    await expect(page.getByRole("columnheader", { name: "When (Asia/Kolkata)" })).toBeVisible();
  });

  await test.step("create a role, and keep the last owner", async () => {
    await page.getByRole("link", { name: "Roles" }).click();
    await page.getByRole("button", { name: "Create role" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name").fill("Auditor");
    await dialog.getByLabel("View the audit log").check();
    await dialog.getByRole("button", { name: "Create role" }).click();
    await expect(page.getByRole("heading", { name: "Auditor" })).toBeVisible();

    await page.getByRole("link", { name: "Access", exact: true }).click();
    await page.getByRole("button", { name: "Manage Asha Rao" }).click();
    await page.getByRole("dialog").getByLabel("Role").selectOption({ label: "Auditor" });
    await page.getByRole("button", { name: "Change role" }).click();
    await expect(page.getByText("must keep at least one owner")).toBeVisible();
    await page.keyboard.press("Escape");
  });

  await test.step("sign out", async () => {
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login$/);
    await page.goto("/app");
    await expect(page).toHaveURL(/\/login$/);
  });

  await test.step("reset the password", async () => {
    await page.getByRole("link", { name: "Forgot your password?" }).click();
    // The sign-in page has an Email field too, so wait until the next page is there.
    await expect(page.getByRole("heading", { name: "Reset your password" })).toBeVisible();
    await page.getByLabel("Email").fill(email);
    await page.getByRole("button", { name: "Send link" }).click();
    await expect(page.getByText("Check your inbox")).toBeVisible();
    await page.goto(await emailedLink(request, email, "Reset your password"));
    await page.getByLabel("New password").fill(NEW_PASSWORD);
    await page.getByRole("button", { name: "Change password" }).click();
    await expect(page.getByText("Your password is changed")).toBeVisible();
    await signIn(page, email, NEW_PASSWORD);
    await expect(page.getByRole("heading", { name: "Lotus Support" })).toBeVisible();
  });

  expect(problems).toEqual([]);
});
