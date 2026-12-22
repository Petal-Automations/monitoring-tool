import { expect, test } from "@playwright/test";

import { emailedLink, PASSWORD, registerOwner, signIn, watchForProblems } from "./helpers";

test("an owner decides what is deleted, and can stop it", async ({ page, request }) => {
  const problems = watchForProblems(page);
  const email = `deletion-${Date.now()}@example.com`;
  await registerOwner(request, email, "Palar Traders");
  await signIn(page, email);
  await expect(page.getByRole("heading", { name: "Palar Traders" })).toBeVisible();

  await test.step("choose how long data is kept", async () => {
    await page.goto("/app/settings");
    const panel = page.getByRole("region", { name: "How long data is kept" });
    await expect(panel.getByLabel(/^Activity/)).toHaveValue("365");
    await panel.getByLabel(/^Activity/).fill("7");
    await panel.getByRole("button", { name: "Save times" }).click();
    await expect(panel.getByText("Enter 30 to 3650 days, or leave it empty")).toBeVisible();
    await panel.getByLabel(/^Activity/).fill("90");
    await panel.getByLabel(/^Attendance/).fill("60");
    await panel.getByRole("button", { name: "Save times" }).click();
    await expect(panel.getByRole("alert")).toContainText("before the activity");
    await panel.getByLabel(/^Attendance/).fill("400");
    await panel.getByRole("button", { name: "Save times" }).click();
    await expect(panel.getByText(/deletes nothing before/)).toBeVisible();
    await page.reload();
    await expect(panel.getByLabel(/^Attendance/)).toHaveValue("400");
  });

  await test.step("delete the records of a former employee", async () => {
    await page.goto("/app/employees");
    await page.getByRole("button", { name: "Add employee" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Full name").fill("Ravi Kumar");
    await dialog.getByLabel("Work email").fill(`ravi-${email}`);
    await dialog.getByRole("button", { name: "Add employee" }).click();
    await page.getByRole("button", { name: "Edit Ravi Kumar" }).click();
    await page.getByRole("button", { name: "Deactivate…" }).click();
    await page.getByRole("button", { name: "Deactivate employee" }).click();
    await expect(dialog).toBeHidden();
    await page.getByLabel("Status").selectOption("inactive");
    await page.getByRole("button", { name: "Edit Ravi Kumar" }).click();
    await dialog.getByRole("button", { name: "Delete all records…" }).click();
    await dialog.getByLabel("Name of the employee").fill("Ravi");
    await dialog.getByRole("button", { name: "Delete after 7 days" }).click();
    await expect(dialog.getByRole("alert")).toContainText("not the name");
    await dialog.getByLabel("Name of the employee").fill("Ravi Kumar");
    await dialog.getByRole("button", { name: "Delete after 7 days" }).click();
    await expect(dialog).toBeHidden();
    await page.getByRole("button", { name: "Edit Ravi Kumar" }).click();
    await expect(dialog.getByText(/Everything about Ravi Kumar will be deleted/)).toBeVisible();
    await dialog.getByRole("button", { name: "Keep the records" }).click();
    await expect(dialog).toBeHidden();
  });

  await test.step("delete the organization, and keep it after all", async () => {
    await page.goto("/app/settings");
    const panel = page.getByRole("region", { name: "Delete the organization" });
    await panel.getByRole("button", { name: "Delete organization…" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name of the organization").fill("Palar Traders");
    await dialog.getByLabel("Your password").fill(PASSWORD);
    await dialog.getByRole("button", { name: "Delete after 14 days" }).click();
    await expect(panel.getByText(/will be deleted on/)).toBeVisible();
    const link = await emailedLink(request, email, "One of your organizations will be deleted");
    expect(link).toContain("/app/settings");
    await panel.getByRole("button", { name: "Keep the organization" }).click();
    await expect(panel.getByRole("button", { name: "Delete organization…" })).toBeVisible();
  });

  await test.step("the only owner cannot delete their account", async () => {
    await page.goto("/app/account");
    await page.getByRole("button", { name: "Delete account…" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Your password").fill(PASSWORD);
    await dialog.getByRole("button", { name: "Delete account" }).click();
    await expect(dialog.getByRole("alert")).toContainText("only owner");
  });
  expect(problems).toEqual([]);
});
