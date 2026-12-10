import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  outputDir: ".next/checkout-test-results",
  use: { baseURL: "http://127.0.0.1:3108", channel: process.env.CI ? undefined : "chrome" },
  webServer: {
    command: "npm run start -- --hostname 127.0.0.1 --port 3108",
    url: "http://127.0.0.1:3108",
    reuseExistingServer: false,
  },
});
