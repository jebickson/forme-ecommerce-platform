import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  testMatch: "support-live.spec.ts",
  outputDir: ".next/support-test-results",
  use: {
    channel: process.env.CI ? undefined : "chrome",
    baseURL: process.env.SUPPORT_E2E_URL ?? "http://localhost:3000",
    ignoreHTTPSErrors: process.env.SUPPORT_E2E_URL === "https://localhost:13443",
    trace: "off",
    screenshot: "off",
    video: "off",
  },
});
