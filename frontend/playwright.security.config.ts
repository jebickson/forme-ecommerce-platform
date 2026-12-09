import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  testMatch: "security-live.spec.ts",
  outputDir: ".next/security-test-results",
  use: {
    channel: "chrome",
    baseURL: "http://localhost:13208",
    trace: "off",
    screenshot: "off",
    video: "off",
  },
});
