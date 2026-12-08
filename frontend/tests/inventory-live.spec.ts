import { randomUUID } from "node:crypto";
import { expect, test, type BrowserContext } from "@playwright/test";

const authDir = "playwright/.auth";
const mailpit = "http://127.0.0.1:18025";

async function inventoryNotices(context: BrowserContext, productId: string, type: string) {
  const response = await context.request.get("/api/notifications?limit=100");
  if (!response.ok()) return 0;
  const { items } = await response.json() as {
    items: { event_type: string; data: { product_id?: string } }[];
  };
  return items.filter((item) => item.event_type === type && item.data.product_id === productId).length;
}

test("isolated inventory screens send the expected stock notifications", async ({ browser, baseURL }) => {
  test.skip(process.env.INVENTORY_E2E_SAFE_MAIL !== "1", "Requires the Mailpit-only inventory test stack.");
  test.setTimeout(120_000);
  const admin = await browser.newContext({ baseURL, storageState: `${authDir}/admin.json` });
  const customer = await browser.newContext({ baseURL, storageState: `${authDir}/customer.json` });
  const other = await browser.newContext({ baseURL, storageState: `${authDir}/other-customer.json` });
  try {
    const sku = `INV-E2E-${randomUUID().slice(0, 8)}`;
    const title = `E2E stock lamp ${sku}`;
    const created = await admin.request.post("/api/admin/products", {
      data: { name: title, sku, price: 499, stock_quantity: 0, description: "Isolated stock test product.",
        category_id: null, image_urls: [], is_active: true, is_published: true },
    });
    expect(created.status(), await created.text()).toBe(201);
    const product = await created.json() as { id: string };
    const inventory = `/api/admin/inventory/${product.id}`;
    const subscription = `/api/inventory/subscriptions/${product.id}`;
    const unauthorized = await customer.request.get("/api/admin/inventory");
    expect(unauthorized.status()).toBe(403);

    const shopper = await customer.newPage();
    await shopper.goto(`/products/${product.id}`);
    const notify = shopper.getByRole("button", { name: `Notify me for ${title}`, exact: true });
    await expect(notify).toBeVisible();
    await expect(shopper.getByText("Out of stock", { exact: true }).first()).toBeVisible();
    await notify.click();
    await expect.poll(async () => (await (await customer.request.get(subscription)).json()).subscribed).toBe(true);
    expect(await (await other.request.get(subscription)).json()).toEqual({ subscribed: false });

    const operator = await admin.newPage();
    await operator.goto("/admin/inventory");
    await expect(operator.getByRole("heading", { name: /inventory/i }).first()).toBeVisible();
    await operator.getByRole("textbox", { name: "Search inventory" }).fill(sku);
    await operator.getByRole("button", { name: "Search inventory" }).click();
    await expect(operator.getByText(sku, { exact: true })).toBeVisible();
    await operator.getByRole("button", { name: `Manage stock for ${title}` }).click();
    await operator.getByLabel("Low-stock threshold").fill("2");
    const updatedThreshold = operator.waitForResponse((response) =>
      new URL(response.url()).pathname === `${inventory}/threshold` && response.request().method() === "PATCH");
    await operator.getByRole("button", { name: "Save threshold" }).click();
    expect((await updatedThreshold).status()).toBe(200);
    await operator.getByLabel("New available quantity").fill("4");
    await operator.getByLabel("Adjustment reason").fill("Received isolated test restock");
    const updatedStock = operator.waitForResponse((response) =>
      new URL(response.url()).pathname === `${inventory}/adjust` && response.request().method() === "POST");
    await operator.getByRole("button", { name: "Save adjustment" }).click();
    const adjustmentResponse = await updatedStock;
    expect(adjustmentResponse.status()).toBe(200);
    const replenish = adjustmentResponse.request().postDataJSON() as { reason: string };
    const adjusted = await admin.request.post(`${inventory}/adjust`, { data: replenish });
    expect(adjusted.status(), await adjusted.text()).toBe(200);
    const history = await admin.request.get(`${inventory}/movements`);
    expect(history.ok()).toBe(true);
    const { items: movements } = await history.json() as { items: { reason: string }[] };
    expect(movements.filter((item) => item.reason === replenish.reason)).toHaveLength(1);
    const report = await admin.request.get(`/api/admin/inventory/export?q=${sku}`);
    expect(report.ok()).toBe(true);
    expect(report.headers()["content-type"]).toContain("text/csv");
    expect(await report.text()).toContain(sku);

    const restocked = "inventory.product.back_in_stock.v1";
    await expect.poll(() => inventoryNotices(customer, product.id, restocked), { timeout: 25_000 }).toBe(1);
    expect(await inventoryNotices(other, product.id, restocked)).toBe(0);
    const profile = await customer.request.get("/api/auth/me");
    expect(profile.ok()).toBe(true);
    const { email } = await profile.json() as { email: string };
    await expect.poll(async () => {
      const messages = await fetch(`${mailpit}/api/v1/messages?limit=100`);
      if (!messages.ok) return 0;
      const { messages: list } = await messages.json() as { messages: { ID: string; To: { Address: string }[] }[] };
      let found = 0;
      for (const item of list.filter(({ To }) => To.some(({ Address }) => Address === email))) {
        const response = await fetch(`${mailpit}/api/v1/message/${item.ID}`);
        if (!response.ok) continue;
        const { HTML } = await response.json() as { HTML: string };
        if (HTML.includes(title) && HTML.includes(`/products/${product.id}`)) found++;
      }
      return found;
    }, { timeout: 25_000 }).toBe(1);

    for (const [delta, type] of [[-2, "low_stock"], [-2, "out_of_stock"]] as const) {
      const adjusted = await admin.request.post(`${inventory}/adjust`, {
        data: { delta, reason: `Isolated stock alert ${type}`, request_id: randomUUID() },
      });
      expect(adjusted.ok(), await adjusted.text()).toBe(true);
      await expect.poll(() => inventoryNotices(admin, product.id, `inventory.product.${type}.v1`), {
        timeout: 25_000,
      }).toBe(1);
    }
    expect(await inventoryNotices(customer, product.id, "inventory.product.low_stock.v1")).toBe(0);
  } finally {
    await Promise.all([admin.close(), customer.close(), other.close()]);
  }
});
