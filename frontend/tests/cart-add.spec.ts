import { expect, test } from "@playwright/test";

const category = { id: "77c01fac-e8ef-43aa-96bb-ec223bc46161", name: "Tableware" };
const product = { id: "460f1d36-2d5f-4d93-ac95-09a73a281231", category_id: category.id,
  name: "Stoneware cup", stock_quantity: 5, price: "400.00", sku: "CUP", image_urls: [] };

for (const signedIn of [true, false]) {
  test(`category add updates and persists the ${signedIn ? "account" : "guest"} cart`, async ({ page }) => {
    let adds = 0;
    let quantity = 0;
    let finishAdd: () => void = () => {};
    const pending = new Promise<void>((resolve) => { finishAdd = resolve; });
    const response = () => ({ items: quantity ? [{ product, quantity, is_available: true, line_subtotal: (400 * quantity).toFixed(2) }] : [],
      subtotal: (400 * quantity).toFixed(2), item_count: quantity, currency: "INR" });
    await page.route("**/api/**", async (route) => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      if (path === "/api/auth/me") return route.fulfill({ json: signedIn ? { id: "account", first_name: "Casey" } : null });
      if (path === `/api/categories/${category.id}`) return route.fulfill({ json: category });
      if (path === "/api/categories") return route.fulfill({ json: [category] });
      if (path === "/api/products") return route.fulfill({ json: { items: [product], total: 1, offset: 0, limit: 20 } });
      if (path === "/api/cart/items" && request.method() === "POST") {
        expect(request.postDataJSON()).toEqual({ product_id: product.id, quantity: 1 });
        adds++;
        await pending;
        quantity++;
        return route.fulfill({ json: response() });
      }
      if (path === "/api/cart") return route.fulfill({ json: response() });
      if (path === "/api/wishlist") return route.fulfill({ json: [] });
      return route.fulfill({ status: 404, json: { detail: "Not configured in test" } });
    });

    await page.goto(`/categories/${category.id}`);
    const add = page.getByRole("button", { name: "Add Stoneware cup to bag" });
    await add.hover();
    await add.click();
    if (signedIn) {
      await expect(add).toBeDisabled();
      await add.evaluate((button: HTMLButtonElement) => button.click());
      finishAdd();
    }
    await expect(page.getByRole("link", { name: "Shopping bag, 1 items" })).toBeVisible();
    expect(adds).toBe(signedIn ? 1 : 0);
    await page.reload();
    await expect(page.getByRole("link", { name: "Shopping bag, 1 items" })).toBeVisible();
  });
}
