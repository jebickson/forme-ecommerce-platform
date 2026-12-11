import { defineConfig } from "@playwright/test";

const containerFrontend = process.env.SHOP_CI_CONTAINER_FRONTEND === "1";

export default defineConfig({
  testDir: "./tests",
  outputDir: ".next/checkout-test-results",
  use: {
    baseURL: containerFrontend ? "https://localhost:13443" : "http://127.0.0.1:3108",
    channel: process.env.CI ? undefined : "chrome",
    ignoreHTTPSErrors: containerFrontend,
    trace: "off",
    screenshot: "off",
    video: "off",
  },
  webServer: containerFrontend ? undefined : {
    command: "npm run start -- --hostname 127.0.0.1 --port 3108",
    url: "http://127.0.0.1:3108",
    reuseExistingServer: false,
  },
});
