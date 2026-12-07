import { expect, test } from "@playwright/test";

test("branded password recovery uses generic copy and redirects after reset", async ({ page }) => {
  const token = "a".repeat(64);
  let submittedEmail: string | undefined;
  let submittedReset: Record<string, string> | undefined;
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;

    if (path.endsWith("/password-reset/request")) {
      submittedEmail = request.postDataJSON().email;
      return route.fulfill({ status: 202, json: {
        message: "If an active account matches that email, a password reset link will be sent.",
      } });
    }
    if (path.endsWith("/password-reset/confirm")) {
      submittedReset = request.postDataJSON();
      return route.fulfill({ json: { message: "Password reset." } });
    }
    return route.fulfill({ status: 401, json: { detail: "Sign in to continue." } });
  });

  await page.goto("/login");
  await expect(page).toHaveTitle(/JebicksonShop/);
  await expect(page.getByRole("link", { name: "JebicksonShop home" })).toBeVisible();
  await page.getByRole("link", { name: "Forgot password?" }).click();
  await expect(page).toHaveURL(/\/forgot-password$/);
  await expect(page.getByRole("button", { name: "Send reset link" })).toBeEnabled();
  await page.locator("#recovery-email").fill("buyer@example.test");
  await expect(page.locator("#recovery-email")).toHaveValue("buyer@example.test");
  await page.getByRole("button", { name: "Send reset link" }).click();
  await expect(page.getByText("If an active account matches that email, a password reset link will be sent.")).toBeVisible();
  expect(submittedEmail).toBe("buyer@example.test");

  await page.goto("/reset-password");
  await expect(page.locator("main [role=alert]")).toContainText("missing or invalid");
  await page.goto("/reset-password#token=" + token);
  await expect(page.getByLabel("New password", { exact: true })).toBeVisible();
  await expect(page).toHaveURL(/\/reset-password$/);
  await page.getByLabel("New password", { exact: true }).fill("NewPass123");
  await page.getByRole("button", { name: "Show new password" }).click();
  await expect(page.getByLabel("New password", { exact: true })).toHaveAttribute("type", "text");
  await page.getByLabel("Confirm password", { exact: true }).fill("WrongPass123");
  await page.getByRole("button", { name: "Reset password" }).click();
  await expect(page.locator("main [role=alert]")).toContainText("Passwords do not match");
  expect(submittedReset).toBeUndefined();
  await page.getByLabel("Confirm password", { exact: true }).fill("NewPass123");
  await page.getByRole("button", { name: "Reset password" }).click();
  await expect(page).toHaveURL(/\/login$/);
  expect(submittedReset).toEqual({ token, password: "NewPass123", confirm_password: "NewPass123" });
});
