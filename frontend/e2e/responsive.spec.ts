import { expect, test } from "@playwright/test";

import { createMeetingsViaApi, expectNoHorizontalOverflow, registerViaApi } from "./helpers";

const VIEWPORTS = [
  { name: "mobile", width: 390, height: 844 },
  { name: "tablet", width: 820, height: 1180 },
  { name: "desktop", width: 1440, height: 900 },
];

for (const vp of VIEWPORTS) {
  test(`layout works on ${vp.name}`, async ({ page }) => {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    const user = await registerViaApi(page, "Rory Responsive With A Fairly Long Name");
    const [id] = await createMeetingsViaApi(page.request, user, [
      "A very long meeting title that should truncate gracefully instead of overflowing the layout",
    ]);

    for (const path of ["/dashboard", "/meetings", `/meetings/${id}`, "/settings", "/upload"]) {
      await page.goto(path);
      await expect(page.locator("main").first()).toBeVisible();
      await page.waitForLoadState("networkidle");
      await expectNoHorizontalOverflow(page);
    }
    await page.goto("/login").catch(() => undefined);

    await page.goto("/dashboard");
    const desktop = vp.width >= 1024;
    const menuButton = page.getByRole("button", { name: "Open navigation" });
    if (desktop) {
      await expect(menuButton).toBeHidden();
      await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
    } else {
      await menuButton.click();
      const drawer = page.getByRole("dialog");
      await drawer.getByRole("link", { name: "Settings" }).click();
      await expect(page).toHaveURL(/\/settings$/);
      await expect(drawer).toBeHidden();
    }
  });
}
