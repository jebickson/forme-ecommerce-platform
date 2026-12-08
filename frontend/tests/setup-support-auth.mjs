import { createHmac } from "node:crypto";
import { readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const authDir = new URL("../playwright/.auth/", import.meta.url);
const envFile = new URL("support-e2e.env", authDir);
const config = await readFile(envFile, "utf8");
const secret = /^SECRET_KEY=([a-f0-9]{32})\r?$/m.exec(config)?.[1];
if (!secret) throw new Error("The isolated environment must have its own generated key.");

const accounts = ["customer", "admin", "other-customer"].map((role) => ({
  role,
  email: `support-e2e-${role}@example.com`,
  password: "A1!" + createHmac("sha256", secret).update(role).digest("hex").slice(0, 40),
}));

if (process.argv.includes("--register")) {
  const userService = "http://127.0.0.1:18101";
  for (const { role, email, password } of accounts) {
    const response = await fetch(`${userService}/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password, first_name: "Support E2E", last_name: role }),
    });
    if (response.status !== 201 && response.status !== 409) {
      throw new Error(`Isolated account registration failed for ${role}: HTTP ${response.status}`);
    }
    if (role !== "admin") continue;
    const login = await fetch(`${userService}/auth/login`, {
      method: "POST",
      body: new URLSearchParams({ username: email, password }),
    });
    if (!login.ok) throw new Error(`Isolated admin login failed: HTTP ${login.status}`);
    const { access_token } = await login.json();
    const profile = await fetch(`${userService}/users/me`, { headers: { Authorization: `Bearer ${access_token}` } });
    if (!profile.ok) throw new Error(`Isolated admin profile failed: HTTP ${profile.status}`);
    const { id } = await profile.json();
    await writeFile(envFile, config.replace(/^ADMIN_USER_IDS=.*\r?\n?/gm, "").trimEnd() + `\nADMIN_USER_IDS=${id}\n`);
  }
  console.log("Three isolated test accounts are ready.");
} else {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    for (const { role, email, password } of accounts) {
      const context = await browser.newContext({ baseURL: "http://localhost:13108" });
      try {
        const response = await context.request.post(role === "admin" ? "/api/admin/login" : "/api/auth/login", {
          data: { email, password },
        });
        if (!response.ok()) throw new Error(`Isolated storefront login failed for ${role}: HTTP ${response.status()}`);
        await context.storageState({ path: fileURLToPath(new URL(`${role}.json`, authDir)) });
      } finally {
        await context.close();
      }
    }
    console.log("Saved three isolated sessions to the gitignored authentication directory.");
  } finally {
    await browser.close();
  }
}
