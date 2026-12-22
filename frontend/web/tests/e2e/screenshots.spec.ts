import { expect, test } from "@playwright/test";

import {
  AGENT,
  emailedLink,
  openOrganization,
  PASSWORD,
  signIn,
  startAgent,
  watchForProblems,
} from "./helpers";

test("a picture goes from the computer to the people who may see it", async ({
  page,
  request,
  browser,
}) => {
  test.skip(!AGENT, "Set E2E_AGENT to the built WorkPulse.Agent.Harness.dll");
  test.setTimeout(180_000);
  const problems = watchForProblems(page);
  const owner = `shots-${Date.now()}@example.com`;
  const { headers, create } = await openOrganization(request, owner, "Lotus Support");
  const email = `ravi-${Date.now()}@example.com`;
  const ravi = await create("/employees", { full_name: "Ravi Kumar", work_email: email });
  const { link } = await create("/devices/enrollments", { employee_id: ravi.id });
  const { say, agentSays, quit } = await startAgent(link);
  await agentSays("state: Connected Off");

  await signIn(page, owner);
  await test.step("turn pictures on", async () => {
    await page.getByRole("link", { name: "Monitoring" }).click();
    await page.getByRole("button", { name: "Edit Standard" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Active, idle and break time").check();
    await dialog.getByLabel("Programs in front").check();
    await dialog.getByLabel("Pictures of the screens").check();
    await dialog.getByLabel("How often").selectOption("Every minute");
    await dialog.getByLabel("Delete after days").fill("7");
    await dialog.getByRole("button", { name: "Save policy" }).click();
    await expect(page.getByText("A picture of your screens about every minute")).toBeVisible();
  });

  await test.step("the agent takes one after the employee accepted", async () => {
    await agentSays("Connected NoticeNotAccepted");
    say("work excel.exe");
    say("accept");
    await agentSays("Connected Recording");
    await agentSays("picture taken", 80_000);
    await page.waitForTimeout(3_000);
    await quit();
  });

  const shot = page.getByRole("button", { name: /^Open the picture of Ravi Kumar at/ });
  await test.step("it stays closed until someone opens it", async () => {
    await page.getByRole("link", { name: "Screenshots" }).click();
    await expect(shot).toContainText("excel.exe");
    await expect(shot).toContainText("Not opened");
    await shot.click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText("Nobody has opened this picture.")).toBeVisible();
    await dialog.getByRole("button", { name: "Show this picture" }).click();
    const image = dialog.getByRole("img");
    await expect(image).toHaveJSProperty("naturalWidth", 1280);
    await expect(dialog.getByRole("region", { name: "Access history" })).toContainText("Asha Rao");
    // Without the signature, the address opens nothing.
    const address = new URL((await image.getAttribute("src"))!);
    expect((await request.get(address.origin + address.pathname)).status()).toBe(403);
    await dialog.getByRole("button", { name: "Close" }).click();
  });

  await test.step("the employee sees it, and who looked at it", async () => {
    const roles: { id: string; key: string }[] = await (
      await request.get("/api/v1/roles", { headers })
    ).json();
    await create("/employees/invitations", {
      employee_id: ravi.id,
      role_id: roles.find((role) => role.key === "employee")!.id,
    });
    const invitation = await emailedLink(request, email, "Join Lotus Support on WorkPulse AI");
    const accepted = await request.post("/api/v1/invitations/accept", {
      data: { token: invitation.split("#token=")[1], password: PASSWORD },
    });
    expect(accepted.ok(), await accepted.text()).toBe(true);
    const own = await (await browser.newContext()).newPage();
    await signIn(own, email);
    await expect(own.getByRole("link", { name: "Screenshots" })).toHaveCount(0);
    const mine = own.getByRole("region", { name: "Pictures of your screens" });
    await mine.getByRole("button", { name: "Show this picture" }).click();
    await expect(mine.getByRole("img")).toHaveJSProperty("naturalWidth", 1280);
    await mine.getByRole("button", { name: /^Open the picture/ }).click();
    const history = own.getByRole("dialog").getByRole("region", { name: "Access history" });
    await expect(history).toContainText("Asha Rao");
    await expect(history).toContainText("Ravi Kumar");
    await own.context().close();
  });

  await test.step("deleting removes it", async () => {
    await page.getByRole("link", { name: "Screenshots" }).click();
    await shot.click();
    await page.getByRole("button", { name: "Delete this picture" }).click();
    await page.getByRole("button", { name: "Confirm: Delete this picture" }).click();
    await expect(page.getByText("There are no pictures")).toBeVisible();
  });
  expect(problems).toEqual([]);
});
