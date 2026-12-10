import { createHmac, randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { expect, test, type Browser, type BrowserContext } from "@playwright/test";

const baseURL = process.env.SECURITY_E2E_ORIGIN ?? "http://localhost:13208";
const ignoreHTTPSErrors = baseURL === "https://localhost:13443";
const userService = "http://127.0.0.1:18201";
const authDir = process.env.SHOP_CI_CHECKOUT === "1" ? "playwright/.auth/security-ci" : "playwright/.auth/security";
const sameOrigin = { Origin: baseURL };
const mailpit = "http://127.0.0.1:18225";

type Role = "customer" | "admin" | "other-customer";
type Session = { id: string; current: boolean };

test.skip(process.env.SECURITY_E2E_ISOLATED !== "1",
  "Requires the dedicated Mailpit-only security test project and generated authentication states.");

function contextFor(browser: Browser, role: Role) {
  return browser.newContext({ baseURL, ignoreHTTPSErrors, storageState: `${authDir}/${role}.json` });
}

async function freshCustomer(browser: Browser) {
  const configuration = await readFile(`${authDir}/stack.env`, "utf8");
  const secret = /^SECRET_KEY=([a-f0-9]{64})\r?$/m.exec(configuration)?.[1];
  if (!secret) throw new Error("Isolated security auth setup is required.");
  const password = "A1!" + createHmac("sha256", secret).update("customer").digest("hex").slice(0, 40);
  const context = await browser.newContext({ baseURL, ignoreHTTPSErrors });
  const signedIn = await context.request.post("/api/auth/login", {
    data: { email: "security-e2e-customer@example.com", password },
    headers: sameOrigin,
  });
  if (!signedIn.ok()) {
    await context.close();
    throw new Error(`Isolated customer sign-in returned HTTP ${signedIn.status()}`);
  }
  return context;
}

async function sessions(context: BrowserContext) {
  const response = await context.request.get("/api/auth/sessions");
  expect(response.status()).toBe(200);
  return (await response.json() as { items: Session[] }).items;
}

async function authCookie(context: BrowserContext, name: string) {
  const cookie = (await context.cookies(baseURL)).find((entry) => entry.name === name);
  if (!cookie) throw new Error(`Missing expected ${name} cookie`);
  return cookie.value;
}

test("the storefront protects administration and exposes hardened browser headers", async ({ browser, page }) => {
  const customer = await contextFor(browser, "customer");
  const admin = await contextFor(browser, "admin");
  try {
    const passwordReset = await page.goto("/reset-password");
    expect(passwordReset?.headers()["referrer-policy"]).toBe("no-referrer");
    expect(passwordReset?.headers()["x-content-type-options"]).toBe("nosniff");
    const account = await page.goto("/account");
    expect(Boolean(account?.headers()["content-security-policy"])).toBe(true);
    expect((await page.request.get("/api/admin/security/events")).status()).toBe(401);
    expect((await customer.request.get("/api/admin/security/events")).status()).toBe(403);

    const shop = await customer.newPage();
    await shop.goto("/admin");
    await expect(shop.getByRole("heading", { name: "Admin access only" })).toBeVisible();
    const response = await admin.request.get("/api/admin/security/events?limit=5");
    expect(response.status()).toBe(200);
    const { items } = await response.json() as { items: Record<string, unknown>[] };
    expect(Array.isArray(items)).toBe(true);
    for (const entry of items) {
      expect(Object.keys(entry).every((key) => ["id", "kind", "user_id", "created_at"].includes(key))).toBe(true);
    }
    const dashboard = await admin.newPage();
    await dashboard.goto("/admin/security");
    await expect(dashboard.getByRole("heading", { name: "Security activity" })).toBeVisible();
    await expect(dashboard.getByText("admin login success", { exact: true }).first()).toBeVisible();
    await expect(dashboard.getByRole("heading", { name: "Active sessions" })).toBeVisible();
    const security = (await admin.cookies(baseURL))
      .filter(({ name }) => ["store_access", "store_refresh"].includes(name))
      .map(({ httpOnly, sameSite }) => ({ httpOnly, sameSite }));
    expect(security).toEqual([{ httpOnly: true, sameSite: "Lax" }, { httpOnly: true, sameSite: "Lax" }]);
  } finally {
    await Promise.all([customer.close(), admin.close()]);
  }
});

test("the HTTPS browser connects to support with the correct session", async ({ browser }) => {
  test.skip(!ignoreHTTPSErrors, "Requires the isolated Caddy HTTPS and support stack.");
  const customer = await contextFor(browser, "customer");
  const outsider = await contextFor(browser, "other-customer");
  try {
    const response = await customer.request.post("/api/support/tickets", {
      headers: sameOrigin,
      data: {
        category: "general",
        subject: "Isolated HTTPS support verification",
        message: "Verify the secure support socket.",
        client_request_id: randomUUID(),
      },
    });
    expect(response.ok()).toBe(true);
    const { id } = await response.json() as { id: string };
    const connect = async (context: BrowserContext) => {
      const page = await context.newPage();
      const document = await page.goto("/login");
      expect(document?.headers()["strict-transport-security"]).toBeTruthy();
      return page.evaluate((ticket) => new Promise<string>((resolve) => {
        const url = new URL(`/ws/support/tickets/${ticket}`, window.location.href);
        url.protocol = "wss:";
        const ws = new WebSocket(url);
        const timer = setTimeout(() => { ws.close(); resolve("timeout"); }, 8000);
        ws.onopen = () => { clearTimeout(timer); ws.close(); resolve("connected"); };
        ws.onerror = () => { clearTimeout(timer); resolve("denied"); };
        ws.onclose = () => { clearTimeout(timer); resolve("denied"); };
      }), id);
    };
    expect(await connect(customer)).toBe("connected");
    expect(await connect(outsider)).toBe("denied");
    const support = await customer.newPage();
    await support.goto(`/support?ticket=${id}`);
    await expect(support.getByText("· Connected", { exact: true })).toBeVisible({ timeout: 12000 });
  } finally {
    await customer.close();
    await outsider.close();
  }
});

test("system health is visible only to administrators", async ({ browser, page }) => {
  test.setTimeout(60_000);
  const customer = await contextFor(browser, "customer");
  const admin = await contextFor(browser, "admin");
  try {
    expect((await page.request.get("/api/admin/health")).status()).toBe(401);
    expect((await customer.request.get("/api/admin/health")).status()).toBe(403);
    const response = await admin.request.get("/api/admin/health");
    expect(response.status()).toBe(200);
    const health = await response.json();
    expect(health.services).toHaveLength(8);
    expect(health.services.map((service: { name: string }) => service.name)).toContain("Support Service");
    if (process.env.SECURITY_E2E_MONITORING === "1") {
      await expect.poll(async () => {
        const metrics = await (await admin.request.get("/api/admin/health")).json();
        return {
          servicesWithoutUptime: metrics.services
            .filter((service: { uptime_seconds: number | null }) => service.uptime_seconds === null)
            .map((service: { name: string }) => service.name),
          rabbitmq: metrics.infrastructure.find((item: { name: string }) => item.name === "RabbitMQ")?.status,
        };
      }, { timeout: 45_000 }).toEqual({ servicesWithoutUptime: [], rabbitmq: "healthy" });
    }
    const dashboard = await admin.newPage();
    await dashboard.goto("/admin/health");
    await expect(dashboard.getByRole("heading", { name: "System health" })).toBeVisible();
    await expect(dashboard.getByRole("heading", { name: "Infrastructure" })).toBeVisible();
    await expect(dashboard.getByRole("heading", { name: "Recent incidents" })).toBeVisible();
  } finally {
    await customer.close();
    await admin.close();
  }
});

test("backup status and requests are restricted to administrators", async ({ browser, page }) => {
  const customer = await contextFor(browser, "customer");
  const admin = await contextFor(browser, "admin");
  try {
    expect((await page.request.get("/api/admin/backup")).status()).toBe(401);
    expect((await customer.request.get("/api/admin/backup")).status()).toBe(403);
    expect((await customer.request.post("/api/admin/backup", { headers: sameOrigin })).status()).toBe(403);
    const status = await admin.request.get("/api/admin/backup");
    if (process.env.SECURITY_E2E_BACKUP === "1") {
      expect(status.status()).toBe(200);
      const result = await status.json();
      expect(result.history.length).toBeGreaterThan(0);
      expect(Object.keys(result.history[0])).not.toContain("snapshot");
      expect((await admin.request.post("/api/admin/backup", { headers: sameOrigin })).status()).toBe(202);
      expect((await admin.request.post("/api/admin/backup", { headers: sameOrigin })).status()).toBe(409);
      const dashboard = await admin.newPage();
      await dashboard.goto("/admin/backup");
      await expect(dashboard.getByRole("heading", { name: "Backup and recovery" })).toBeVisible();
      await expect(dashboard.getByRole("heading", { name: "Backup history" })).toBeVisible();
    } else {
      expect(status.status()).toBe(503);
    }
  } finally {
    await Promise.all([customer.close(), admin.close()]);
  }
});

test("isolated checkout captures through the mock gateway and notifies the owner", async ({ browser }) => {
  test.skip(process.env.SHOP_CI_CHECKOUT !== "1", "Requires the CI-only payment gateway.");
  test.setTimeout(90_000);
  const customer = await contextFor(browser, "customer");
  const admin = await contextFor(browser, "admin");
  const outsider = await contextFor(browser, "other-customer");
  try {
    const confirmationCount = async () => {
      const response = await customer.request.get(mailpit + "/api/v1/messages?limit=100");
      expect(response.status()).toBe(200);
      const result = await response.json() as { messages: { Subject: string; To: { Address: string }[] }[] };
      return result.messages.filter((message) => message.Subject === "Payment confirmed"
        && message.To.some(({ Address }) => Address === "security-e2e-customer@example.com")).length;
    };
    const previousConfirmations = await confirmationCount();
    const sku = randomUUID();
    const product = await admin.request.post("/api/admin/products", {
      headers: sameOrigin,
      data: {
        name: "CI checkout mug", description: null, sku, price: 420, stock_quantity: 4,
        category_id: null, image_urls: [],
      },
    });
    expect(product.status()).toBe(201);
    const address = await customer.request.post("/api/addresses", {
      headers: sameOrigin,
      data: {
        recipient_name: "CI Fixture", phone: "+919123456789", address_line1: "12 Garden Lane",
        city: "Bengaluru", state: "Karnataka", postal_code: "560001", country: "India", is_default: true,
      },
    });
    expect([200, 201]).toContain(address.status());
    const cart = await customer.request.post("/api/cart/items", {
      headers: sameOrigin, data: { product_id: (await product.json()).id, quantity: 1 },
    });
    expect(cart.status()).toBe(200);
    const orderResponse = await customer.request.post("/api/orders", {
      headers: { ...sameOrigin, "Idempotency-Key": randomUUID() },
      data: { address_id: (await address.json()).id },
    });
    expect(orderResponse.status()).toBe(201);
    const { order } = await orderResponse.json();
    const foreignOrder = await outsider.request.get(`/api/orders/${order.id}`);
    expect([403, 404]).toContain(foreignOrder.status());

    const checkoutResponse = await customer.request.post(`/api/payments/orders/${order.id}/checkout`, {
      headers: { ...sameOrigin, "Idempotency-Key": randomUUID() },
    });
    expect(checkoutResponse.status()).toBe(201);
    const checkout = await checkoutResponse.json();
    expect(checkout.gateway_order_id).toMatch(/^order_ci_/);
    expect(checkout.currency).toBe("INR");
    expect(checkout.amount_paise).toBe(Math.round(Number(order.subtotal) * 100));
    expect(checkout.amount_paise).toBe(42_000);

    const paymentId = `pay_ci_${checkout.gateway_order_id}`;
    const verification = await customer.request.post("/api/payments/verify", {
      headers: sameOrigin,
      data: {
        razorpay_order_id: checkout.gateway_order_id, razorpay_payment_id: paymentId,
        razorpay_signature: createHmac("sha256", "fixture-only")
          .update(`${checkout.gateway_order_id}|${paymentId}`).digest("hex"),
      },
    });
    expect(verification.status()).toBe(200);
    expect(await verification.json()).toMatchObject({ status: "paid", order_id: order.id });
    await expect.poll(confirmationCount, { timeout: 30_000 }).toBe(previousConfirmations + 1);
  } finally {
    await Promise.all([customer.close(), admin.close(), outsider.close()]);
  }
});

test("cross-origin and oversized changes are denied without altering the active account", async ({ browser }) => {
  const customer = await contextFor(browser, "customer");
  try {
    const denial = await customer.request.post("/api/auth/logout", {
      headers: { Origin: "http://localhost:13209" },
    });
    expect(denial.status()).toBe(403);
    const oversized = await customer.request.patch("/api/auth/me", {
      headers: sameOrigin,
      data: { first_name: "A".repeat(257 * 1024) },
    });
    expect(oversized.status()).toBe(413);
    const profile = await customer.request.get("/api/auth/me");
    expect(profile.status()).toBe(200);
    expect((await profile.json() as { first_name: string }).first_name).toBe("Security E2E");
  } finally {
    await customer.close();
  }
});

test("users can revoke their own session while foreign sessions remain private", async ({ browser }) => {
  const first = await contextFor(browser, "customer");
  const second = await freshCustomer(browser);
  const other = await contextFor(browser, "other-customer");
  try {
    const own = (await sessions(first)).find((entry) => entry.current);
    const sibling = (await sessions(second)).find((entry) => entry.current);
    const foreign = (await sessions(other)).find((entry) => entry.current);
    expect(Boolean(own && sibling && foreign)).toBe(true);
    if (!own || !sibling || !foreign) return;
    expect(own.id === sibling.id).toBe(false);
    expect((await sessions(first)).some((entry) => entry.id === foreign.id)).toBe(false);
    expect((await first.request.delete(`/api/auth/sessions/${foreign.id}`, { headers: sameOrigin })).status()).toBe(404);
    expect((await other.request.get("/api/auth/me")).status()).toBe(200);
    expect((await first.request.delete(`/api/auth/sessions/${sibling.id}`, { headers: sameOrigin })).status()).toBe(204);
    expect((await second.request.get("/api/auth/me")).status()).toBe(401);
    expect((await first.request.get("/api/auth/me")).status()).toBe(200);
  } finally {
    await Promise.all([first.close(), second.close(), other.close()]);
  }
});

test("refresh rotates credentials and normal logout revokes the server session", async ({ browser }) => {
  const rotating = await freshCustomer(browser);
  const signingOut = await freshCustomer(browser);
  try {
    const refreshToken = await authCookie(rotating, "store_refresh");
    const rotated = await rotating.request.post(`${userService}/auth/refresh`, {
      data: { refresh_token: refreshToken },
    });
    expect(rotated.status()).toBe(200);
    const updated = await rotated.json() as { access_token: string; refresh_token: string };
    expect(typeof updated.access_token === "string" && typeof updated.refresh_token === "string").toBe(true);
    expect(updated.refresh_token !== refreshToken).toBe(true);
    const check = await rotating.request.get(`${userService}/auth/session`, {
      headers: { Authorization: `Bearer ${updated.access_token}` },
    });
    expect(check.status()).toBe(204);

    const authenticatedBefore = await authCookie(signingOut, "store_access");
    expect((await signingOut.request.post("/api/auth/logout", { headers: sameOrigin })).ok()).toBe(true);
    expect((await signingOut.cookies(baseURL)).some(({ name }) => name === "store_access")).toBe(false);
    expect((await signingOut.request.get(`${userService}/auth/session`, {
      headers: { Authorization: `Bearer ${authenticatedBefore}` },
    })).status()).toBe(401);
  } finally {
    await Promise.all([rotating.close(), signingOut.close()]);
  }
});

test("a Mailpit recovery link resets the isolated password and revokes its previous session", async ({ browser }) => {
  test.skip(process.env.SECURITY_E2E_MAILPIT !== "1", "Requires the isolated Mailpit notification worker.");
  const context = await browser.newContext({ baseURL, ignoreHTTPSErrors });
  const email = `recovery-${randomUUID()}@example.com`;
  const password = "OriginalPass1";
  const replacement = "ReplacementPass2";
  try {
    const registered = await context.request.post(userService + "/auth/register", {
      data: { email, password, first_name: "Isolated", last_name: "Recovery" },
    });
    expect(registered.status()).toBe(201);
    const signedIn = await context.request.post("/api/auth/login", { headers: sameOrigin, data: { email, password } });
    expect(signedIn.status()).toBe(200);
    const access = await authCookie(context, "store_access");
    const request = await context.request.post("/api/auth/password-reset/request", { headers: sameOrigin, data: { email } });
    expect(request.ok()).toBe(true);

    let resetToken = "";
    await expect.poll(async () => {
      const result = await context.request.get(mailpit + "/api/v1/messages?limit=50");
      if (!result.ok()) return false;
      const { messages } = await result.json() as { messages?: { ID: string; Subject: string; To: { Address: string }[] }[] };
      const matches = messages?.filter((item) => item.Subject === "Reset your JebicksonShop password" && item.To.some((to) => to.Address === email));
      if (matches?.length !== 1) return false;
      const message = await context.request.get(mailpit + "/api/v1/message/" + matches[0].ID);
      const { HTML } = await message.json() as { HTML: string };
      resetToken = /reset-password#token=([0-9a-f]{64})/.exec(HTML)?.[1] ?? "";
      return Boolean(resetToken);
    }, { timeout: 20000 }).toBe(true);

    const confirm = { token: resetToken, password: replacement, confirm_password: replacement };
    const change = await context.request.post("/api/auth/password-reset/confirm", { headers: sameOrigin, data: confirm });
    expect(change.ok()).toBe(true);
    expect((await context.request.get(userService + "/auth/session", { headers: { Authorization: `Bearer ${access}` } })).status()).toBe(401);
    expect((await context.request.post("/api/auth/password-reset/confirm", { headers: sameOrigin, data: confirm })).status()).toBe(400);
    expect((await context.request.post("/api/auth/login", { headers: sameOrigin, data: { email, password: replacement } })).status()).toBe(200);
  } finally {
    await context.close();
  }
});
