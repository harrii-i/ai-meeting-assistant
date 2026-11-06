import { expect, test } from "@playwright/test";

test("home page reaches the backend and reports dependency health", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "MeetScribe" })).toBeVisible();
  await expect(page.getByText("Healthy")).toBeVisible();
  await expect(page.getByText(/Connected · [\d.]+ ms/)).toHaveCount(2);
});
