import { expect, test } from "@playwright/test";

import { openOrganization, PASSWORD, signIn, watchForProblems } from "./helpers";
import { appCode, turnOnSecondStep } from "./second-factor";

test("a person signs in with a second step, and turns it off again", async ({ page, request }) => {
  const problems = watchForProblems(page);
  const email = `second-step-${Date.now()}@example.com`;
  await openOrganization(request, email, "Tamraparni Press");
  await signIn(page, email);
  await expect(page.getByRole("heading", { name: "Tamraparni Press" })).toBeVisible();
  await page.goto("/app/account");
  const { secret, codes } = await turnOnSecondStep(page);
  await expect(page.getByText(/10 of 10 recovery codes left/)).toBeVisible();

  const signOut = async () => {
    await page.context().clearCookies();
    await signIn(page, email);
    await expect(page.getByRole("heading", { name: "Enter your code" })).toBeVisible();
  };
  await signOut();
  await page.getByLabel("Code").fill("000000");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "not correct" })).toBeVisible();
  await page.getByLabel("Code").fill(appCode(secret, 1));
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Tamraparni Press" })).toBeVisible();

  await signOut();
  await page.getByLabel("Code").fill(codes[0]);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Tamraparni Press" })).toBeVisible();

  await page.goto("/app/account");
  await expect(page.getByText(/9 of 10 recovery codes left/)).toBeVisible();
  await page.getByRole("button", { name: "Turn off" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Password").fill(PASSWORD);
  await dialog.getByLabel("Code").fill(codes[1]);
  await dialog.getByRole("button", { name: "Turn off" }).click();
  await expect(page.getByRole("button", { name: "Set up" })).toBeVisible();
  expect(problems).toEqual([]);
});
