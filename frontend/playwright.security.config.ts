import { defineConfig } from "@playwright/test";

const baseURL = process.env.SECURITY_E2E_ORIGIN ?? "http://localhost:13208";
if (!["http://localhost:13208", "https://localhost:13443"].includes(baseURL)) {
  throw new Error("Security browser tests require the isolated storefront.");
}

export default defineConfig({
  testDir: "./tests",
  testMatch: "security-live.spec.ts",
  outputDir: ".next/security-test-results",
  use: {
    channel: process.env.CI ? undefined : "chrome",
    baseURL,
    ignoreHTTPSErrors: baseURL === "https://localhost:13443",
    trace: "off",
    screenshot: "off",
    video: "off",
  },
});
