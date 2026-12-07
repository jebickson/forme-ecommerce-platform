import { expect, test } from "@playwright/test";

test("out-of-stock items stay saved and a move removes only after cart success", async ({ page }) => {
  const available = "00000000-0000-4000-8000-000000000001";
  const soldOut = "00000000-0000-4000-8000-000000000002";
  let ids = [available, soldOut];
  let rejectCart = true;
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/auth/me") return route.fulfill({ json: { id: "shopper", first_name: "Test" } });
    if (path === "/api/wishlist") return route.fulfill({ json: ids });
    if (path.startsWith("/api/wishlist/") && route.request().method() === "DELETE") {
      ids = ids.filter((id) => !path.endsWith(id));
      return route.fulfill({ status: 204 });
    }
    if (path.startsWith("/api/products/")) {
      const id = path.split("/").pop();
      return route.fulfill({ json: { id, name: id === available ? "Oak bowl" : "Linen cloth", stock_quantity: id === available ? 3 : 0, price: "1500.00", image_urls: [] } });
    }
    if (path === "/api/cart/items" && rejectCart) return route.fulfill({ status: 409, json: { detail: "Cart rejected the item." } });
    if (path.startsWith("/api/cart")) return route.fulfill({ json: { items: [], subtotal: "0.00" } });
    return route.fulfill({ status: 404, json: {} });
  });

  await page.goto("/wishlist");
  await expect(page.getByRole("link", { name: "Wishlist, 2 items" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Out of stock" })).toBeDisabled();
  await page.getByRole("button", { name: "Move to bag" }).click();
  await expect(page.getByText("Cart rejected the item.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Wishlist, 2 items" })).toBeVisible();
  rejectCart = false;
  await page.getByRole("button", { name: "Move to bag" }).click();
  await expect(page.getByRole("link", { name: "Wishlist, 1 items" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Oak bowl", exact: true })).toHaveCount(0);
});
