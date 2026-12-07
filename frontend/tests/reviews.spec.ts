import { expect, test } from "@playwright/test";

test("product reviews show published ratings and filter by stars", async ({ page }) => {
  const id = "00000000-0000-4000-8000-000000000010";
  const published = {
    id: "00000000-0000-4000-8000-000000000011", product_id: id,
    title: "Lovely texture", description: "Looks and feels exactly as described.",
    rating: 5, status: "published", helpful: 2, response: null,
    created_at: "2026-06-01T00:00:00Z",
  };
  await page.route("**/api/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === `/api/products/${id}`) return route.fulfill({ json: {
      id, name: "Linen towel", price: "1500.00", stock_quantity: 3, image_urls: [], sku: "LINEN",
    } });
    if (url.pathname === `/api/reviews/products/${id}/summary`) return route.fulfill({ json: {
      total: 1, average: 5, distribution: { 1: 0, 2: 0, 3: 0, 4: 0, 5: 1 },
    } });
    if (url.pathname === `/api/reviews/products/${id}`) return route.fulfill({ json: {
      items: url.searchParams.get("rating") === "1" ? [] : [published], more: false,
    } });
    if (url.pathname === "/api/auth/me") return route.fulfill({ json: null });
    return route.fulfill({ json: { items: [], total: 0 } });
  });
  await page.goto(`/products/${id}`);
  await expect(page.getByRole("heading", { name: "Customer reviews" })).toBeVisible();
  await expect(page.getByText("5.0 / 5 · 1 review")).toBeVisible();
  await expect(page.getByText("Verified Purchase", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Lovely texture" })).toBeVisible();
  await page.getByRole("combobox", { name: "Rating", exact: true }).selectOption("1");
  await expect(page.getByText("No reviews match this selection.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Lovely texture" })).toHaveCount(0);
});
