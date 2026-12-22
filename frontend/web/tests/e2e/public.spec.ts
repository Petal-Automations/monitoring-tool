import { expect, test } from "@playwright/test";

import { watchForProblems } from "./helpers";

test("a visitor reads every public page without an account", async ({ page }) => {
  const problems = watchForProblems(page);
  await page.goto("/");
  const pages = page.getByRole("navigation", { name: "Pages" });
  for (const [link, title, text] of [
    ["Features", "Features", "Attendance"],
    ["How it works", "How it works", "5. The employee reads and accepts"],
    ["Security and privacy", "Security and privacy", "Never recorded"],
    ["Pricing", "Pricing", "Professional"],
    ["Contact", "Contact", "Your employer uses WorkPulse AI"],
  ]) {
    await pages.getByRole("link", { name: link }).click();
    await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
    await expect(page).toHaveTitle(`${title} | WorkPulse AI`);
    await expect(page.getByText(text, { exact: true }).first()).toBeVisible();
  }
  await expect(page.getByRole("link", { name: "help@example.com" })).toHaveAttribute(
    "href",
    "mailto:help@example.com",
  );

  // The menu has to fit on a small phone.
  await page.setViewportSize({ width: 320, height: 640 });
  for (const path of ["/", "/features", "/how-it-works", "/security", "/pricing", "/contact"]) {
    await page.goto(path);
    const wider = () =>
      page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(await wider(), path).toBeLessThanOrEqual(0);
  }
  expect(problems).toEqual([]);
});
