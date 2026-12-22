import { expect, type APIRequestContext, type Page } from "@playwright/test";

const MAILPIT = process.env.E2E_MAILPIT_URL ?? "http://localhost:8025";
export const PASSWORD = "Correct-Horse-Battery-9";

/** Link from the newest email with this subject, delivered by the real worker over SMTP. */
export async function emailedLink(
  request: APIRequestContext,
  to: string,
  subject: string,
): Promise<string> {
  let link = "";
  await expect
    .poll(
      async () => {
        const query = encodeURIComponent(`to:${to} subject:"${subject}"`);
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

export async function signIn(page: Page, email: string, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

/** Registers through the API. The onboarding test covers the same steps in the browser. */
export async function registerOwner(request: APIRequestContext, email: string, org: string) {
  const registered = await request.post("/api/v1/auth/register", {
    data: { full_name: "Asha Rao", email, password: PASSWORD, organization_name: org },
  });
  expect(registered.status()).toBe(202);
  const link = await emailedLink(request, email, "Verify your email address");
  const token = link.split("#token=")[1];
  const verified = await request.post("/api/v1/auth/verify-email", { data: { token } });
  expect(verified.ok()).toBe(true);
}

/** Collects script errors and Content Security Policy violations. */
export function watchForProblems(page: Page): string[] {
  const problems: string[] = [];
  page.on("console", (message) => {
    // The browser also logs refused requests, which the tests provoke on purpose.
    if (message.type() === "error" && !/status of (400|401|403|404|409|422)/.test(message.text()))
      problems.push(message.text());
  });
  page.on("pageerror", (error) => problems.push(String(error)));
  return problems;
}
