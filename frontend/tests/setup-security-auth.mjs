import { createHmac, randomBytes } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const fixture = process.env.SHOP_CI_CHECKOUT === "1" ? "security-ci" : "security";
const authDir = new URL(`../playwright/.auth/${fixture}/`, import.meta.url);
const envFile = new URL("stack.env", authDir);
const userService = "http://127.0.0.1:18201";
const storefront = process.env.SECURITY_E2E_ORIGIN ?? "http://localhost:13208";
const isolatedTls = storefront === "https://localhost:13443";
if (!isolatedTls && storefront !== "http://localhost:13208") {
  throw new Error("Authentication setup is restricted to the isolated storefront.");
}

if (process.argv.includes("--init")) {
  await mkdir(authDir, { recursive: true });
  const names = [
    "SECRET_KEY", "POSTGRES_PASSWORD", "RABBITMQ_APP_PASSWORD", "USER_SERVICE_TOKEN",
    "PASSWORD_RESET_MAIL_TOKEN", "PASSWORD_RESET_SIGNING_KEY",
  ];
  try {
    await writeFile(envFile, names.map((name) => `${name}=${randomBytes(32).toString("hex")}`).join("\n") + "\n",
      { flag: "wx", mode: 0o600 });
  } catch (error) {
    if (error.code !== "EEXIST") throw error;
  }
  console.log("Isolated security settings are ready.");
  process.exit(0);
}

const config = await readFile(envFile, "utf8");
const secret = /^SECRET_KEY=([a-f0-9]{64})\r?$/m.exec(config)?.[1];
if (!secret) throw new Error("The isolated environment must have its own generated key.");

const accounts = ["customer", "admin", "other-customer"].map((role) => ({
  role,
  email: `security-e2e-${role}@example.com`,
  password: "A1!" + createHmac("sha256", secret).update(role).digest("hex").slice(0, 40),
}));

if (process.argv.includes("--register")) {
  for (const { role, email, password } of accounts) {
    const registered = await fetch(`${userService}/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password, first_name: "Security E2E", last_name: role }),
    });
    if (registered.status !== 201 && registered.status !== 409) {
      throw new Error(`Isolated registration failed for ${role}: HTTP ${registered.status}`);
    }
    if (role !== "admin") continue;
    const login = await fetch(`${userService}/auth/login`, {
      method: "POST",
      body: new URLSearchParams({ username: email, password }),
    });
    if (!login.ok) throw new Error(`Isolated admin login failed: HTTP ${login.status}`);
    const { access_token } = await login.json();
    const profile = await fetch(`${userService}/users/me`, {
      headers: { Authorization: `Bearer ${access_token}` },
    });
    if (!profile.ok) throw new Error(`Isolated admin profile failed: HTTP ${profile.status}`);
    const { id } = await profile.json();
    await writeFile(envFile, config.replace(/^ADMIN_USER_IDS=.*\r?\n?/gm, "").trimEnd() + `\nADMIN_USER_IDS=${id}\n`,
      { mode: 0o600 });
  }
  console.log("Three isolated accounts are registered.");
} else {
  const browser = await chromium.launch({ channel: process.env.CI ? undefined : "chrome" });
  try {
    for (const { role, email, password } of accounts) {
      const context = await browser.newContext({ baseURL: storefront, ignoreHTTPSErrors: isolatedTls });
      try {
        const path = role === "admin" ? "/api/admin/login" : "/api/auth/login";
        const response = await context.request.post(path, {
          data: { email, password },
          headers: { Origin: storefront },
        });
        if (!response.ok()) throw new Error(`Isolated sign-in failed for ${role}: HTTP ${response.status()}`);
        await context.storageState({ path: fileURLToPath(new URL(`${role}.json`, authDir)) });
      } finally {
        await context.close();
      }
    }
    console.log("Saved three sessions under the gitignored Playwright auth directory.");
  } finally {
    await browser.close();
  }
}
