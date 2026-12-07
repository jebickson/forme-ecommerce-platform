import { expect, test } from "@playwright/test";

import type { ShippingAddress } from "../src/lib/types";

const home: ShippingAddress = {
  id: "64a71179-97de-417e-a339-6f8ff4f1ac2f",
  recipient_name: "Casey Home",
  phone: "+91 91234 56789",
  address_line1: "12 Garden Lane",
  address_line2: null,
  city: "Bengaluru",
  state: "Karnataka",
  postal_code: "560001",
  country: "India",
  is_default: true,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const office: ShippingAddress = {
  ...home,
  id: "bbeba84d-7eed-4200-a532-faa88cad6994",
  recipient_name: "Casey Office",
  address_line1: "34 Lake Road",
  is_default: false,
};

test("defaults to the saved address and reuses another saved card for multiple orders", async ({ page }) => {
  const submittedIds: string[] = [];
  const idempotencyKeys: string[] = [];
  const appliedCoupons: (string | undefined)[] = [];
  let addressWrites = 0;

  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/auth/me") {
      return route.fulfill({ json: {
        id: "e43a58c3-af9d-45eb-abc8-06f1066cb969", first_name: "Casey",
        last_name: "Test", email: "casey@example.test", is_active: true, is_verified: true,
        created_at: home.created_at, updated_at: home.updated_at,
      } });
    }
    if (path === "/api/cart") {
      return route.fulfill({ json: {
        items: [{
          product: { id: "df2298f4-5d69-411a-978a-ff2046eee8bd", name: "Stoneware cup", price: "400.00", stock_quantity: 3 },
          quantity: 1, is_available: true, line_subtotal: "400.00",
        }],
        subtotal: "400.00", item_count: 1, currency: "INR",
      } });
    }
    if (path === "/api/addresses") {
      if (request.method() !== "GET") addressWrites++;
      // Return the non-default first so the test exercises the explicit default rule.
      return route.fulfill({ json: [office, home] });
    }
    if (path === "/api/coupons/quote") {
      expect(request.postDataJSON()).toEqual({ code: "SAVE10" });
      return route.fulfill({ json: { code: "SAVE10", subtotal: "400.00", discount: "40.00", payable: "360.00" } });
    }
    if (path === "/api/orders" && request.method() === "POST") {
      submittedIds.push(request.postDataJSON().address_id);
      appliedCoupons.push(request.postDataJSON().coupon_code);
      if (request.postDataJSON().coupon_code) expect(request.postDataJSON().expected_discount).toBe("40.00");
      idempotencyKeys.push(request.headers()["idempotency-key"]);
      return route.fulfill({ status: 201, json: {
        order: { id: "checkout-test-" + submittedIds.length }, cart_cleared: true,
      } });
    }
    return route.fulfill({ status: 404, json: { detail: "Test route not configured." } });
  });

  for (const attempt of [1, 2]) {
    await page.goto("/checkout");
    if (attempt === 1) {
      await page.getByRole("textbox", { name: "Coupon code" }).fill("save10");
      await page.getByRole("button", { name: "Apply", exact: true }).click();
      await expect(page.getByText("₹360.00", { exact: true })).toBeVisible();
      await page.reload();
      await expect(page.getByText("₹360.00", { exact: true })).toBeVisible();
    }
    await expect(page.getByRole("radio", { name: "Casey Home, 12 Garden Lane" })).toBeChecked();
    await expect(page.getByRole("radio", { name: "Casey Office, 34 Lake Road" })).not.toBeChecked();
    await page.getByText("Casey Office", { exact: true }).click();
    await expect(page.getByRole("radio", { name: "Casey Office, 34 Lake Road" })).toBeChecked();
    await expect(page.getByRole("heading", { name: "New shipping address" })).toHaveCount(0);
    await page.getByRole("button", { name: /Place order/ }).click();
    await expect(page).toHaveURL(new RegExp("/orders/checkout-test-" + attempt + "$"));
  }

  expect(submittedIds).toEqual([office.id, office.id]);
  expect(appliedCoupons).toEqual(["SAVE10", undefined]);
  expect(new Set(idempotencyKeys).size).toBe(2);
  expect(addressWrites).toBe(0);
});
