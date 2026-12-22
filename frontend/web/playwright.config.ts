import { defineConfig, devices } from "@playwright/test";

// Runs against the Docker Compose stack, so it covers the real gateway, API, worker and database.
export default defineConfig({
  testDir: "tests/e2e",
  timeout: 45_000,
  workers: 1,
  forbidOnly: !!process.env.CI,
  reporter: "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:8080",
    trace: "retain-on-failure",
    // Set this to use an installed Chrome or Chromium instead of Playwright's own download.
    launchOptions: { executablePath: process.env.E2E_BROWSER_PATH },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
