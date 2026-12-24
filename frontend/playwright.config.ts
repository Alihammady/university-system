import { defineConfig } from "@playwright/test";

// E2E against a running stack (API + web, seeded synthetic data). Set E2E_PASSWORD to the
// SEED_USER_PASSWORD used when seeding. E2E_CHANNEL=msedge uses an installed Edge browser.
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  // Some pages wait on several API calls (LMS analytics take a few seconds on the seeded data).
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL || "http://localhost:3000",
    channel: process.env.E2E_CHANNEL || undefined,
    trace: "retain-on-failure",
  },
});
