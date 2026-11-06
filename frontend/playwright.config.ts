import { defineConfig, devices } from "@playwright/test";

/**
 * E2E tests run against an already-running stack (API + frontend).
 * BASE_URL defaults to the local dev port. Set PW_CHANNEL=chrome to use an
 * installed Google Chrome instead of Playwright's bundled Chromium.
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.BASE_URL ?? "http://localhost:3010",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"], channel: process.env.PW_CHANNEL || undefined },
    },
  ],
});
