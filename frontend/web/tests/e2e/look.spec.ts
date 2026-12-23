import { expect, test } from "@playwright/test";

import { registerOwner, signIn, watchForProblems } from "./helpers";

test("dark colors stay after a reload, and the menu works on a phone", async ({
  page,
  request,
}) => {
  const problems = watchForProblems(page);
  const owner = `look-${Date.now()}@example.com`;
  await registerOwner(request, owner, "Kaveri Textiles");
  await page.setViewportSize({ width: 360, height: 740 });
  await signIn(page, owner);
  await expect(page.getByRole("heading", { name: "Kaveri Textiles" })).toBeVisible();

  await test.step("choose a theme", async () => {
    const background = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    const light = await background();
    await page.getByRole("button", { name: "Colors" }).click();
    await page.getByRole("menuitem", { name: "Dark" }).click();
    expect(await background()).not.toBe(light);
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    expect(await background()).not.toBe(light);
  });

  await test.step("open a page from the menu", async () => {
    await expect(page.getByRole("link", { name: "Employees" })).toHaveCount(0);
    await page.getByRole("button", { name: "Open the menu" }).click();
    await page.getByRole("link", { name: "Employees" }).click();
    await expect(page.getByRole("heading", { name: "Employees", level: 1 })).toBeVisible();
    await expect(page.getByRole("dialog")).toHaveCount(0);
  });

  await test.step("nothing is wider than the phone", async () => {
    for (const path of [
      "/app",
      "/app/live",
      "/app/attendance",
      "/app/analytics",
      "/app/settings",
    ]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      const wider = () =>
        page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(await wider(), path).toBeLessThanOrEqual(0);
    }
  });
  expect(problems).toEqual([]);
});
