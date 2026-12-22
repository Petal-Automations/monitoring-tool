import { spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { expect, test } from "@playwright/test";

import { PASSWORD, registerOwner, signIn, watchForProblems } from "./helpers";

const AGENT = process.env.E2E_AGENT;

test("activity follows the policy, from the computer to attendance", async ({ page, request }) => {
  test.skip(!AGENT, "Set E2E_AGENT to the built WorkPulse.Agent.Harness.dll");
  test.setTimeout(120_000);
  const problems = watchForProblems(page);
  const owner = `hr-${Date.now()}@example.com`;
  await registerOwner(request, owner, "Lotus Support");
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
  // Days from midnight to midnight, so that the test does not depend on the time at which it runs.
  const schedules = await (await request.get("/api/v1/schedules", { headers })).json();
  const days = [0, 1, 2, 3, 4, 5, 6].map((weekday) => ({
    weekday,
    start_time: "00:00",
    end_time: "00:00",
  }));
  await request.patch(`/api/v1/schedules/${schedules[0].id}`, { headers, data: { days } });
  const ravi = await create("/employees", { full_name: "Ravi Kumar", work_email: "r@example.com" });
  await create("/employees", { full_name: "Leela Nair", work_email: "l@example.com" });
  const { link } = await create("/devices/enrollments", { employee_id: ravi.id });

  const folder = await mkdtemp(join(tmpdir(), "workpulse-agent-"));
  const agent = spawn("dotnet", [AGENT!, folder, link]);
  let output = "";
  agent.stdout.on("data", (data) => (output += data));
  agent.stderr.on("data", (data) => (output += data));
  const ended = new Promise<number | null>((resolve) => agent.on("exit", resolve));
  const say = (command: string) => agent.stdin.write(`${command}\n`);
  const agentSays = (text: string) =>
    expect.poll(() => output, { timeout: 20_000 }).toContain(text);
  await agentSays("state: Connected Off");

  await signIn(page, owner);
  await test.step("turn recording on", async () => {
    await page.getByRole("link", { name: "Monitoring" }).click();
    await expect(page.getByText("Which program is in front")).toBeHidden();
    await page.getByRole("button", { name: "Edit Standard" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Active, idle and break time").check();
    await dialog.getByLabel("Programs in front").check();
    await dialog.getByLabel("Websites in front").check();
    await dialog.getByLabel("Only during working hours").uncheck();
    await dialog.getByLabel("Websites that are never recorded").fill("https://bank.example");
    await dialog.getByRole("button", { name: "Save policy" }).click();
    await expect(dialog.getByRole("alert")).toContainText("must be a domain");
    await dialog.getByLabel("Websites that are never recorded").fill("bank.example");
    await dialog.getByRole("button", { name: "Save policy" }).click();
    await expect(page.getByText("Which program is in front")).toBeVisible();
  });

  await test.step("nothing is recorded before the employee accepts", async () => {
    await agentSays("Connected NoticeNotAccepted");
    say("work secret.exe secret.example");
    await page.getByRole("link", { name: "Computers" }).click();
    await expect(page.getByText("Notice not accepted")).toBeVisible();
    say("idle");
    say("accept");
    await agentSays("Connected Recording");
  });

  await test.step("work, idle and a break", async () => {
    for (const command of [
      "work excel.exe",
      "work msedge.exe shop.example",
      "work msedge.exe www.bank.example",
      "idle",
      "break",
      "back",
      "work excel.exe",
    ]) {
      say(command);
      await page.waitForTimeout(2_000);
    }
    say("quit");
    expect(await ended, output).toBe(0);
  });

  await test.step("the day is in attendance", async () => {
    await page.getByRole("link", { name: "Attendance", exact: true }).click();
    await expect(page.getByRole("row", { name: /Leela Nair/ })).not.toContainText("Present");
    await expect(page.getByRole("row", { name: /Ravi Kumar/ })).toContainText("Present");
    await page.getByRole("link", { name: "Ravi Kumar" }).click();
    await page.getByText("Show as a list").click();
    const list = page.getByRole("region", { name: "Timeline" }).getByRole("listitem");
    for (const kind of ["Active", "Idle", "Break"])
      await expect(list.filter({ hasText: new RegExp(`^${kind} \\d`) }).first()).toBeVisible();
    await expect(page.getByRole("region", { name: "Programs" })).toContainText("excel.exe");
    const websites = page.getByRole("region", { name: "Websites" });
    await expect(websites).toContainText("shop.example");
    await expect(page.locator("main")).not.toContainText(/bank\.example|secret/);
  });

  await test.step("a correction shows its reason", async () => {
    await page.getByRole("button", { name: "Correct…" }).click();
    const dialog = page.getByRole("dialog");
    const left = await dialog.getByLabel("Left").inputValue();
    await dialog.getByLabel("Came").fill(`${left.slice(0, 10)}T00:00`);
    await dialog.getByLabel("Reason").fill("Client visit");
    await dialog.getByRole("button", { name: "Save correction" }).click();
    await expect(page.getByText("Corrected: Client visit")).toBeVisible();
  });

  await rm(folder, { recursive: true });
  expect(problems).toEqual([]);
});
