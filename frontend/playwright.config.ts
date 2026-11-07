import { defineConfig, devices } from "@playwright/test";

/**
 * E2E tests run against an already-running stack (API + frontend) and create real
 * users and meetings — point them at a disposable database, never production.
 *
 * BASE_URL: the frontend (default http://localhost:3010).
 * E2E_API_URL: the API that frontend was built against (default http://localhost:8020/api/v1).
 * PW_CHANNEL=chrome uses an installed Google Chrome instead of Playwright's bundled Chromium.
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
