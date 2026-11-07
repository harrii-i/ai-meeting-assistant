import { expect, test } from "@playwright/test";

import { PASSWORD, registerViaApi } from "./helpers";

test("profile, appearance, password and system status", async ({ page }) => {
  const user = await registerViaApi(page, "Pat Profile");
  await page.goto("/settings");

  // Profile
  await expect(page.getByLabel("Email")).toHaveValue(user.email);
  await expect(page.getByLabel("Email")).toBeDisabled();
  const save = page.getByRole("button", { name: "Save changes" });
  await expect(save).toBeDisabled();
  await page.getByLabel("Full name").fill("Patricia Profile");
  await save.click();
  await expect(page.getByText("Profile updated")).toBeVisible();
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: "Welcome back, Patricia" })).toBeVisible();
  await page.goto("/settings");

  // Appearance (persisted by next-themes)
  await page.getByRole("radio", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.getByRole("radio", { name: "Light" }).click();
  await expect(page.locator("html")).not.toHaveClass(/dark/);

  // Password change
  await page.getByLabel("Current password").fill("Wrong-pass-1");
  await page.getByLabel("New password", { exact: true }).fill("Brand-new-pass-9");
  await page.getByLabel("Confirm new password").fill("Brand-new-pass-9");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText("Current password is incorrect")).toBeVisible();
  await page.getByLabel("Current password").fill(PASSWORD);
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText("Password changed")).toBeVisible();
  // This browser keeps its (new) session.
  await page.reload();
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();

  // System status (Phase 0 health check)
  await expect(page.getByText("Healthy")).toBeVisible();
  await expect(page.getByText(/Connected · [\d.]+ ms/)).toHaveCount(2);
});
