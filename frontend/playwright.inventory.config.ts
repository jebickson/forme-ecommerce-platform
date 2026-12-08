import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  testMatch: "inventory-live.spec.ts",
  outputDir: ".next/inventory-test-results",
  use: { channel: "chrome", baseURL: "http://localhost:13108" },
});
