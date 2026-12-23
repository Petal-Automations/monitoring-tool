import { spawn } from "node:child_process";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { expect, test } from "@playwright/test";

import { registerOwner, signIn, watchForProblems } from "./helpers";

// The real agent core, without its Windows parts. See DEVELOPMENT.md for how to build it.
const AGENT = process.env.E2E_AGENT;

test("an agent links, reports and is revoked", async ({ page, request }) => {
  test.skip(!AGENT, "Set E2E_AGENT to the built WorkPulse.Agent.Harness.dll");
  const problems = watchForProblems(page);
  const owner = `it-${Date.now()}@example.com`;
  await registerOwner(request, owner, "Lotus Support");
  await signIn(page, owner);

  await page.getByRole("link", { name: "Employees" }).click();
  await page.getByRole("button", { name: "Add employee" }).click();
  await page.getByRole("dialog").getByLabel("Full name").fill("Ravi Kumar");
  await page.getByRole("dialog").getByLabel("Work email").fill("ravi@example.com");
  await page.getByRole("dialog").getByRole("button", { name: "Add employee" }).click();
  await expect(page.getByRole("row", { name: /Ravi Kumar/ })).toBeVisible();

  await page.getByRole("link", { name: "Computers" }).click();
  await page.getByRole("button", { name: "Add a computer" }).click();
  await page.getByLabel("Who works on this computer?").fill("ravi");
  await page.getByRole("button", { name: "Ravi Kumar" }).click();
  // The administrator learns now, and not after the installation, that activity is still off.
  await expect(page.getByRole("dialog")).toContainText("turn them on in Monitoring");
  const downloading = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download for Ravi Kumar" }).click();
  const download = await downloading;
  expect(download.suggestedFilename()).toBe("WorkPulse setup - Ravi Kumar.exe");
  const setup = await download.path();
  await page.getByText("The agent is already on that computer").click();
  const link = await page.getByLabel("Link for the agent").inputValue();
  expect((await readFile(setup)).toString("latin1").endsWith(`\nWORKPULSE-LINK:${link}`)).toBe(
    true,
  );
  await page.keyboard.press("Escape");

  const folder = await mkdtemp(join(tmpdir(), "workpulse-agent-"));
  const start = (...args: string[]) => {
    const agent = spawn("dotnet", [AGENT!, folder, ...args]);
    let output = "";
    agent.stdout.on("data", (data) => (output += data));
    agent.stderr.on("data", (data) => (output += data));
    const ended = new Promise<number | null>((resolve) => agent.on("exit", resolve));
    return { agent, output: () => output, ended };
  };

  await test.step("link, report and shut down", async () => {
    const first = start(setup);
    await expect.poll(first.output, { timeout: 20_000 }).toContain("state: Connected");
    first.agent.stdin.write("quit\n");
    expect(await first.ended, first.output()).toBe(0);

    await page.reload();
    const row = page.getByRole("row", { name: /Ravi Kumar/ });
    await expect(row).toContainText("TEST-PC");
    await expect(row).toContainText("Not connected");
    await row.getByRole("button", { name: /Details/ }).click();
    await expect(page.getByRole("dialog")).toContainText("Agent started");
    await expect(page.getByRole("dialog")).toContainText("Computer shut down");
    await page.keyboard.press("Escape");
  });

  await test.step("the link does not work twice", async () => {
    const otherFolder = await mkdtemp(join(tmpdir(), "workpulse-agent-"));
    const thief = spawn("dotnet", [AGENT!, otherFolder, link]);
    expect(await new Promise((resolve) => thief.on("exit", resolve))).not.toBe(0);
    await rm(otherFolder, { recursive: true });
  });

  await test.step("start again without a link, then lose access", async () => {
    const second = start();
    await expect.poll(second.output, { timeout: 20_000 }).toContain("state: Connected");
    await page.getByRole("button", { name: /Details of TEST-PC/ }).click();
    await page.getByRole("button", { name: "Revoke…" }).click();
    await page.getByRole("button", { name: "Revoke computer" }).click();
    await expect(page.getByText("No computer is linked yet")).toBeVisible();
    await expect.poll(second.output).toContain("Your organization unlinked this computer");
    second.agent.stdin.write("quit\n");
    await second.ended;
  });

  await rm(folder, { recursive: true });
  expect(problems).toEqual([]);
});
