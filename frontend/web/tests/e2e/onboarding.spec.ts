import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const MAILPIT = process.env.E2E_MAILPIT_URL ?? "http://localhost:8025";
const PASSWORD = "Correct-Horse-Battery-9";
const NEW_PASSWORD = "Entirely-New-Phrase-77";
const email = `owner-${Date.now()}@example.com`;

/** Link from the newest email with this subject, delivered by the real worker over SMTP. */
async function emailedLink(request: APIRequestContext, subject: string): Promise<string> {
  let link = "";
  await expect
    .poll(
      async () => {
        const query = encodeURIComponent(`to:${email} subject:"${subject}"`);
        const found = await (await request.get(`${MAILPIT}/api/v1/search?query=${query}`)).json();
        if (!found.messages?.length) return false;
        const id = found.messages[0].ID;
        const message = await (await request.get(`${MAILPIT}/api/v1/message/${id}`)).json();
        link = message.Text.match(/https?:\S+/)?.[0] ?? "";
        return link !== "";
      },
      { timeout: 20_000 },
    )
    .toBe(true);
  return link;
}

async function signIn(page: Page, password: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

test("an owner registers, configures the organization and recovers the account", async ({
  page,
  context,
  request,
}) => {
  const problems: string[] = [];
  page.on("console", (message) => {
    // Failed requests are logged by the browser too; the ones below are expected by the test.
    if (message.type() === "error" && !/status of (400|401|403|409|422)/.test(message.text()))
      problems.push(message.text());
  });
  page.on("pageerror", (error) => problems.push(String(error)));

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

    await signIn(page, PASSWORD);
    await expect(page.getByText("Verify your email address first")).toBeVisible();
  });

  await test.step("verify and sign in", async () => {
    await page.goto(await emailedLink(request, "Verify your email address"));
    await page.getByRole("button", { name: "Verify my email address" }).click();
    await page.getByRole("link", { name: "Sign in" }).click();
    await signIn(page, "Wrong-Password-123");
    await expect(page.getByText("The email or password is not correct.")).toBeVisible();
    await signIn(page, PASSWORD);
    await expect(page.getByRole("heading", { name: "Lotus Support" })).toBeVisible();
    await expect(page.getByText("Monitoring is off")).toBeVisible();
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

    await page.getByRole("link", { name: "Members" }).click();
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
    await page.goto(await emailedLink(request, "Reset your password"));
    await page.getByLabel("New password").fill(NEW_PASSWORD);
    await page.getByRole("button", { name: "Change password" }).click();
    await expect(page.getByText("Your password is changed")).toBeVisible();
    await signIn(page, NEW_PASSWORD);
    await expect(page.getByRole("heading", { name: "Lotus Support" })).toBeVisible();
  });

  expect(problems).toEqual([]);
});
