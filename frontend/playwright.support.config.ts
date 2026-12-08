import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  testMatch: "support-live.spec.ts",
  outputDir: ".next/support-test-results",
  use: { channel: "chrome", baseURL: process.env.SUPPORT_E2E_URL ?? "http://localhost:3000" },
});
