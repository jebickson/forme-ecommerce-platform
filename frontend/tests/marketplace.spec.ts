import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";

const category = { id: "b838ac28-55cc-4cc1-8eb5-bcac7d98ffd0", name: "Furniture", image_url: "/product-images/furniture.jpg" };
const categories = [category, ...[
  ["Home Decor", "home-decor"], ["Kitchenware", "kitchenware"], ["Lighting", "lighting"],
  ["Stationery", "stationery"], ["Accessories", "accessories"],
].map(([name, image], index) => ({ id: `b838ac28-55cc-4cc1-8eb5-bcac7d98ffd${index + 1}`, name, image_url: `/product-images/${image}.jpg` }))];
const product = {
  id: "eaecbc52-62b1-46c4-b889-de96ce6df06d", name: "Oak side table", sku: "TABLE",
  description: "A compact oak side table with a rounded edge.", category_id: category.id,
  stock_quantity: 5, price: "4200.00", compare_at_price: "5000.00", rating_average: 4.5, rating_count: 2,
  image_urls: ["/product-images/furniture.jpg", "/product-images/home-decor.jpg"], attributes: { material: "Oak" },
};
const catalog = [product, ...[
  ["Dinner set", "kitchenware", "2699.00", 8],
  ["Pendant lamp", "lighting", "3299.00", 3],
  ["Cedar vase", "home-decor", "1199.00", 12],
  ["Desk planner", "stationery", "499.00", 9],
  ["Weekender tote", "accessories", "1599.00", 0],
].map(([name, image, price, stock], index) => ({ ...product, id: `eaecbc52-62b1-46c4-b889-de96ce6df06${7 + index}`, name, price, compare_at_price: null, stock_quantity: stock, image_urls: [`/product-images/${image}.jpg`] }))];

async function withCatalog(page: Page) {
  await page.route("**/api/**", async (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === "/api/auth/me") return route.fulfill({ json: null });
    if (pathname === "/api/categories") return route.fulfill({ json: categories });
    if (pathname === `/api/categories/${category.id}`) return route.fulfill({ json: category });
    if (pathname === `/api/products/${product.id}`) return route.fulfill({ json: product });
    if (pathname === "/api/products") return route.fulfill({ json: { items: catalog, total: catalog.length, limit: 12, offset: 0 } });
    if (pathname === "/api/search/suggestions") return route.fulfill({ json: { products: [{ ...product, image_url: product.image_urls[0] }], trending: [] } });
    if (pathname.endsWith("/summary")) return route.fulfill({ json: { total: 2, average: 4.5, distribution: { 4: 1, 5: 1 } } });
    return route.fulfill({ json: { items: [], total: 0 } });
  });
}

async function expectNoPageOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
}

for (const width of [320, 390, 768, 1440]) {
  test(`marketplace navigation, banner and layout at ${width}px`, async ({ page }) => {
    await withCatalog(page);
    await page.setViewportSize({ width, height: width >= 768 ? 1050 : 900 });
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Find your home favourites" })).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Shop by category" }).getByRole("link", { name: "Furniture" })).toBeVisible();
    const rail = page.getByRole("region", { name: "Featured products" });
    await expect(rail.getByRole("link", { name: "Oak side table", exact: true })).toBeVisible();
    await expect(rail.getByText("16% off")).toBeVisible();
    await expectNoPageOverflow(page);
    const screenshots = process.env.SHOP_STOREFRONT_SCREENSHOTS;
    if (screenshots && [390, 1440].includes(width)) {
      await page.locator("img").evaluateAll((images) => Promise.race([
        Promise.allSettled(images.flatMap((image) => {
          const box = image.getBoundingClientRect();
          return box.top < innerHeight && box.left < innerWidth && box.right > 0 ? [(image as HTMLImageElement).decode()] : [];
        })),
        new Promise((resolve) => setTimeout(resolve, 1000)),
      ]));
      await page.screenshot({ path: join(screenshots, `after-${width === 390 ? "mobile" : "desktop"}.png`), animations: "disabled" });
    }
    await page.getByRole("button", { name: "Next banner" }).click();
    await expect(page.getByRole("heading", { name: "A fresh look for your space" })).toBeVisible();
    await page.getByRole("button", { name: "Previous banner" }).click();
    await expect(page.getByRole("heading", { name: "Find your home favourites" })).toBeVisible();
    const mobileNav = page.getByRole("navigation", { name: "Mobile shopping navigation" });
    if (width < 768) await expect(mobileNav.getByRole("link", { name: "Home" })).toHaveAttribute("aria-current", "page");
    else await expect(mobileNav).toBeHidden();
  });
}

test("mobile search, filter drawer and product buy now use existing routes", async ({ page }) => {
  await withCatalog(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const search = page.getByRole("combobox", { name: "Search products" });
  await search.fill("oak");
  await expect(page.getByRole("option", { name: /Oak side table/ })).toBeVisible();
  await page.getByRole("button", { name: "Submit product search" }).click();
  await expect(page).toHaveURL(/\/products\?q=oak$/);
  await page.getByRole("button", { name: /Filters/ }).click();
  const drawer = page.getByRole("dialog", { name: "Product filters" });
  await drawer.getByRole("spinbutton", { name: "Minimum price" }).fill("1000");
  await drawer.getByRole("button", { name: "Apply filters" }).click();
  await expect(drawer).toBeHidden();
  await expect(page).toHaveURL(/q=oak&min_price=1000/);
  await page.getByRole("combobox", { name: "Sort products" }).selectOption("price_asc");
  await expect(page).toHaveURL(/sort=price_asc/);
  await expectNoPageOverflow(page);
  const screenshots = process.env.SHOP_STOREFRONT_SCREENSHOTS;
  if (screenshots) await page.screenshot({ path: join(screenshots, "after-mobile-catalog.png"), animations: "disabled" });
  await page.getByRole("link", { name: "Oak side table", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Specifications" })).toBeVisible();
  await page.getByRole("button", { name: "View product image 2" }).click();
  await expect(page.getByRole("button", { name: "View product image 2" })).toHaveAttribute("aria-pressed", "true");
  const buy = page.getByRole("button", { name: "Buy now" });
  await expect(buy).toBeInViewport();
  await expectNoPageOverflow(page);
  if (screenshots) await page.screenshot({ path: join(screenshots, "after-mobile-product.png"), animations: "disabled" });
  await buy.click();
  await expect(page).toHaveURL(/\/checkout$/);
  await expect(page.getByRole("link", { name: "Shopping bag, 1 items" })).toBeVisible();
});

test("dark theme persists when opening the marketplace catalog", async ({ page }) => {
  await withCatalog(page);
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  await page.getByRole("button", { name: "Switch to dark mode" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.getByRole("link", { name: "Shop all products", exact: true }).click();
  await expect(page.getByRole("heading", { name: "All products" })).toBeVisible();
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  const screenshots = process.env.SHOP_STOREFRONT_SCREENSHOTS;
  if (screenshots) await page.screenshot({ path: join(screenshots, "after-dark-catalog.png"), animations: "disabled" });
});

test("customer login returns to My Orders and the bell opens the notification inbox", async ({ page }) => {
  const buyer = { id: "marketplace-buyer", first_name: "Casey", email: "casey@example.test" };
  const notification = {
    id: "notification-example", title: "Shipment dispatched", message: "Your order has shipped.",
    event_type: "shipment.status_changed.v1", created_at: "2026-01-01T00:00:00Z", read_at: null, data: {},
  };
  let signedIn = false;
  let read = false;
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/auth/me") return route.fulfill({ json: signedIn ? buyer : null });
    if (path === "/api/auth/login" && route.request().method() === "POST") {
      expect(route.request().postDataJSON()).toMatchObject({ email: buyer.email });
      signedIn = true;
      return route.fulfill({ json: buyer });
    }
    if (path === "/api/notifications") return route.fulfill({ json: { unread_count: read ? 0 : 1, items: [read ? { ...notification, read_at: notification.created_at } : notification] } });
    if (path === `/api/notifications/${notification.id}/read`) {
      read = true;
      return route.fulfill({ json: { ...notification, read_at: notification.created_at } });
    }
    if (path === "/api/cart") return route.fulfill({ json: { items: [], item_count: 0, subtotal: "0.00" } });
    return route.fulfill({ json: { items: [], total: 0 } });
  });

  await page.goto("/login?next=%2Forders");
  await page.getByLabel("Email address").fill(buyer.email);
  await page.getByLabel("Password", { exact: true }).fill("FixturePassword9");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "My Orders" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Admin Dashboard", exact: true })).toHaveCount(0);
  await page.getByRole("link", { name: "Notifications, 1 unread" }).click();
  await expect(page.getByRole("heading", { name: "Shipment dispatched" })).toBeVisible();
  await page.getByRole("button", { name: "Mark read", exact: true }).click();
  await expect(page.getByRole("link", { name: "Notifications, 0 unread" })).toBeVisible();
});

test("the payment result and shipment link use the confirmed order from the mock Razorpay flow", async ({ page }) => {
  const orderId = "a8408815-dd0d-4e92-b516-d99c8cf71581";
  const timestamp = "2026-01-01T00:00:00Z";
  let paid = false;
  await page.route("https://checkout.razorpay.com/v1/checkout.js", (route) => route.fulfill({
    contentType: "application/javascript",
    body: `window.Razorpay = class {
      constructor(options) { this.options = options; }
      on() {}
      open() { this.options.handler({razorpay_order_id: this.options.order_id, razorpay_payment_id: 'pay_fixture', razorpay_signature: 'fixture_signature'}); }
    };`,
  }));
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/auth/me") return route.fulfill({ json: null });
    if (path === `/api/orders/${orderId}`) return route.fulfill({ json: {
      id: orderId, order_number: "SHOP-TEST-18", status: paid ? "paid" : "pending_payment",
      payment_reference: paid ? "pay_fixture" : null, subtotal: "4200.00", items: [], status_history: [],
      created_at: timestamp, reservation_expires_at: timestamp,
      shipping_address: { recipient_name: "Test Buyer", city: "Pune", state: "Maharashtra", country: "India" },
    } });
    if (path === `/api/payments/orders/${orderId}/checkout`) {
      expect(request.method()).toBe("POST");
      expect(request.headers()["idempotency-key"]).toBeTruthy();
      return route.fulfill({ json: { key_id: "rzp_test_fixture", amount_paise: 420000, currency: "INR", gateway_order_id: "order_fixture", order_number: "SHOP-TEST-18" } });
    }
    if (path === "/api/payments/verify") {
      expect(request.postDataJSON()).toEqual({ razorpay_order_id: "order_fixture", razorpay_payment_id: "pay_fixture", razorpay_signature: "fixture_signature" });
      paid = true;
      return route.fulfill({ json: { status: "paid" } });
    }
    if (path === `/api/shipments/orders/${orderId}`) return route.fulfill({ json: {
      status: "Shipped", tracking_number: "TRACK-TEST-18", estimated_delivery_at: timestamp,
      status_history: [{ status: "Shipped", note: "Handed to the carrier", created_at: timestamp }],
    } });
    return route.fulfill({ status: 404, json: { detail: "Mock route unavailable" } });
  });

  await page.goto(`/orders/${orderId}`);
  await page.getByRole("button", { name: "Pay for SHOP-TEST-18" }).click();
  await expect(page.getByRole("heading", { name: "Thank you for your order" })).toBeVisible();
  await page.getByRole("link", { name: "View order details" }).click();
  await expect(page.getByRole("heading", { name: "Shipment tracking" })).toBeVisible();
  await expect(page.getByText(/TRACK-TEST-18/)).toBeVisible();
});
