import { execFileSync, spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { expect, type APIRequestContext, type Page } from "@playwright/test";

const MAILPIT = process.env.E2E_MAILPIT_URL ?? "http://localhost:8025";
export const AGENT = process.env.E2E_AGENT;
export const PASSWORD = "Correct-Horse-Battery-9";

/** Link from the newest email with this subject, delivered by the real worker over SMTP. */
export async function emailedLink(
  request: APIRequestContext,
  to: string,
  subject: string,
  timeout = 20_000,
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
      { timeout },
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

/**
 * An address can register ten organizations an hour, and all tests together need more. The limit stays as
 * it is, only its counter starts again. The backend tests check the limit itself.
 */
function forgetRegistrations() {
  const script =
    "for _, k in ipairs(redis.call('KEYS', 'rl:register-ip:*')) do redis.call('DEL', k) end";
  const command = "compose exec -T redis redis-cli EVAL".split(" ");
  execFileSync("docker", [...command, script, "0"], { cwd: "../..", stdio: "pipe" });
}

/** Registers through the API. The onboarding test covers the same steps in the browser. */
export async function registerOwner(request: APIRequestContext, email: string, org: string) {
  forgetRegistrations();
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

/** An organization with working days from midnight to midnight, so that the time of day does not matter. */
export async function openOrganization(request: APIRequestContext, owner: string, name: string) {
  await registerOwner(request, owner, name);
  const login = await request.post("/api/v1/auth/login", {
    data: { email: owner, password: PASSWORD },
  });
  const authorization = `Bearer ${(await login.json()).access_token}`;
  const me = await request.get("/api/v1/auth/me", { headers: { authorization } });
  const headers = {
    authorization,
    "X-Organization-ID": (await me.json()).memberships[0].organization_id,
  };
  const create = async (path: string, data: object) => {
    const response = await request.post(`/api/v1${path}`, { headers, data });
    expect(response.status(), await response.text()).toBe(201);
    return response.json();
  };
  const schedules = await (await request.get("/api/v1/schedules", { headers })).json();
  const days = [0, 1, 2, 3, 4, 5, 6].map((weekday) => ({
    weekday,
    start_time: "00:00",
    end_time: "00:00",
  }));
  await request.patch(`/api/v1/schedules/${schedules[0].id}`, { headers, data: { days } });
  return { headers, create };
}

type Organization = Awaited<ReturnType<typeof openOrganization>>;

/** Invites the employee and accepts, so that they can sign in with `PASSWORD`. */
export async function joinAsEmployee(
  request: APIRequestContext,
  { headers, create }: Organization,
  employeeId: string,
  email: string,
) {
  const roles: { id: string; key: string }[] = await (
    await request.get("/api/v1/roles", { headers })
  ).json();
  await create("/employees/invitations", {
    employee_id: employeeId,
    role_id: roles.find((role) => role.key === "employee")!.id,
  });
  const token = (await emailedLink(request, email, "Join")).split("#token=")[1];
  const accepted = await request.post("/api/v1/invitations/accept", {
    data: { token, password: PASSWORD },
  });
  expect(accepted.ok(), await accepted.text()).toBe(true);
}

/** Starts the real agent core on this computer and links it. */
export async function startAgent(link: string) {
  const folder = await mkdtemp(join(tmpdir(), "workpulse-agent-"));
  const agent = spawn("dotnet", [AGENT!, folder, link]);
  let output = "";
  agent.stdout.on("data", (data) => (output += data));
  agent.stderr.on("data", (data) => (output += data));
  const ended = new Promise<number | null>((resolve) => agent.on("exit", resolve));
  const say = (command: string) => agent.stdin.write(`${command}\n`);
  return {
    say,
    agentSays: (text: string, timeout = 20_000) =>
      expect.poll(() => output, { timeout }).toContain(text),
    quit: async () => {
      say("quit");
      expect(await ended, output).toBe(0);
      await rm(folder, { recursive: true });
    },
  };
}
