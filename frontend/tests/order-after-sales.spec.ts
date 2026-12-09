import { expect, test } from "@playwright/test";

test("delivered order offers a return and invoice, submits a reason, and shows its status", async ({ page }) => {
  const orderId = "64a71179-97de-417e-a339-6f8ff4f1ac2f";
  const invoiceNumber = "INV-TEST-01";
  const timestamp = "2026-01-01T00:00:00Z";
  let selectedReason: string | undefined;
  const address = {
    recipient_name: "Test Buyer", phone: "+91 90000 00000", address_line1: "Test Street",
    address_line2: null, city: "Pune", state: "Maharashtra", postal_code: "411001", country: "India",
  };
  const shipment = {
    order_id: orderId, status: "Delivered", tracking_number: "FORME-TEST",
    estimated_delivery_at: timestamp, status_history: [{ status: "Delivered", note: "Delivered", created_at: timestamp }],
  };
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/orders/" + orderId) {
      return route.fulfill({ json: {
        id: orderId, order_number: "FORME-TEST-01", status: "paid", payment_reference: "pay_test_fixture",
        currency: "INR", subtotal: "400.00", shipping_address: address, created_at: timestamp,
        reservation_expires_at: timestamp, items: [{
          product_id: orderId, product_name: "Test cup", sku: "CUP", unit_price: "400.00",
          line_subtotal: "400.00", quantity: 1,
        }], status_history: [],
      } });
    }
    if (path === `/api/orders/${orderId}/invoice`) return route.fulfill({
      json: { status: "generated", invoice_number: invoiceNumber },
    });
    if (path === `/api/orders/${orderId}/invoice/download`) return route.fulfill({
      contentType: "application/pdf",
      headers: { "Content-Disposition": `attachment; filename="${invoiceNumber}.pdf"` },
      body: "%PDF-1.4\n%%EOF",
    });
    if (path === "/api/shipments/orders/" + orderId) return route.fulfill({ json: shipment });
    if (path.endsWith("/after-sales/eligibility")) return route.fulfill({
      json: { can_return: true, can_cancel: false, return_until: "2027-01-01T00:00:00Z" },
    });
    const caseItem = () => ({
      id: orderId, order_id: orderId, order_number: "FORME-TEST-01", kind: "return",
      status: "requested", reason: selectedReason, decision_note: null, created_at: timestamp,
      updated_at: timestamp, refund_status_available: true, refund: null, refund_eligible: false,
    });
    if (path.endsWith("/after-sales/return") && request.method() === "POST") {
      selectedReason = request.postDataJSON().reason;
      expect(request.postDataJSON()).toMatchObject({
        items: [{ product_id: orderId, quantity: 1 }], description: "Damaged in transit.",
      });
      return route.fulfill({ json: caseItem() });
    }
    if (path.endsWith("/after-sales")) return route.fulfill({ json: selectedReason ? [caseItem()] : [] });
    return route.fulfill({ status: 401, json: { detail: "Mock route not configured." } });
  });
  await page.goto("/orders/" + orderId);
  await expect(page.getByRole("button", { name: "Request return" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Cancel order" })).toHaveCount(0);
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Download invoice" }).click(),
  ]);
  expect(download.suggestedFilename()).toBe(`${invoiceNumber}.pdf`);
  await page.getByRole("button", { name: "Request return" }).click();
  await page.getByLabel("Reason").selectOption("damaged");
  await page.getByLabel("Additional details (optional)").fill("Damaged in transit.");
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Submit return request" }).click();
  await expect(page.getByLabel("Order actions and requests").getByText("requested", { exact: true })).toBeVisible();
  expect(selectedReason).toBe("damaged");
});
