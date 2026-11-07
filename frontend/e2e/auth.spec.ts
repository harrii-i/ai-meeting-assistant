import { expect, test } from "@playwright/test";

import { API_URL, PASSWORD, registerViaApi, uniqueEmail } from "./helpers";

test("protected routes redirect to sign-in and return afterwards", async ({ page }) => {
  await page.goto("/meetings?status=completed");
  await expect(page).toHaveURL(/\/login\?next=%2Fmeetings%3Fstatus%3Dcompleted$/);
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
});

test("registration validates input, then creates the account and signs in", async ({ page }) => {
  await page.goto("/register");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText("Full name is required")).toBeVisible();
  await expect(page.getByText("Email is required")).toBeVisible();

  await page.getByLabel("Full name").fill("Ada Lovelace");
  await page.getByLabel("Email").fill("not-an-email");
  await page.getByLabel("Password", { exact: true }).fill("short");
  await page.getByLabel("Confirm password").fill("different");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText("Enter a valid email address")).toBeVisible();
  await expect(page.getByText("Use at least 8 characters")).toBeVisible();
  await expect(page.getByText("Passwords do not match")).toBeVisible();

  // Password visibility toggle
  const password = page.getByLabel("Password", { exact: true });
  await expect(password).toHaveAttribute("type", "password");
  await page.getByRole("button", { name: "Show password" }).first().click();
  await expect(password).toHaveAttribute("type", "text");

  const email = uniqueEmail("register");
  await page.getByLabel("Email").fill(email);
  await password.fill(PASSWORD);
  await page.getByLabel("Confirm password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();

  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole("heading", { name: "Welcome back, Ada" })).toBeVisible();
});

test("duplicate email shows the backend's error", async ({ page }) => {
  const user = await registerViaApi(page);
  await page.context().clearCookies();
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Dup");
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByLabel("Confirm password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("form", { name: "Create account" }).getByRole("alert")).toContainText("already exists");
});

test("login: invalid credentials, success, logout", async ({ page }) => {
  const user = await registerViaApi(page, "Lena Login");
  await page.context().clearCookies();

  await page.goto("/login?next=/settings");
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Password", { exact: true }).fill("Wrong-password-1");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("form", { name: "Sign in" }).getByRole("alert")).toHaveText(
    "Incorrect email or password.",
  );

  await page.getByLabel("Password", { exact: true }).fill(user.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/settings$/); // honours ?next=
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();

  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("menuitem", { name: "Log out" }).click();
  await expect(page).toHaveURL(/\/login/);

  // The refresh cookie was revoked: a reload doesn't bring the session back.
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login\?next=%2Fdashboard/);
});

test("the session survives a full page reload", async ({ page }) => {
  await registerViaApi(page, "Rita Reload");
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: "Welcome back, Rita" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Welcome back, Rita" })).toBeVisible();
});

test("an expired access token is refreshed transparently", async ({ page }) => {
  await registerViaApi(page, "Tom Token");
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: "Welcome back, Tom" })).toBeVisible();

  // Make the API reject the next meetings call as if the access token had expired.
  let rejected = false;
  await page.route(`${API_URL}/meetings?**`, async (route) => {
    if (!rejected) {
      rejected = true;
      return route.fulfill({
        status: 401,
        contentType: "application/json",
        body: JSON.stringify({
          success: false,
          error: { code: "ACCESS_TOKEN_EXPIRED", message: "Access token expired", details: null, request_id: null },
        }),
      });
    }
    return route.continue();
  });
  const refreshed = page.waitForResponse((r) => r.url() === `${API_URL}/auth/refresh` && r.status() === 200);
  await page.getByRole("link", { name: "All Meetings" }).first().click();
  await refreshed;
  await expect(page.getByRole("heading", { name: "No meetings yet" })).toBeVisible();
  await expect(page).toHaveURL(/\/meetings$/);
});

test("a session that can no longer be refreshed sends the user to sign in", async ({ page }) => {
  await registerViaApi(page, "Sam Session");
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: "Welcome back, Sam" })).toBeVisible();

  await page.context().clearCookies(); // refresh cookie gone
  await page.route(`${API_URL}/meetings?**`, (route) =>
    route.fulfill({
      status: 401,
      contentType: "application/json",
      body: JSON.stringify({
        success: false,
        error: { code: "ACCESS_TOKEN_EXPIRED", message: "Access token expired", details: null, request_id: null },
      }),
    }),
  );
  await page.getByRole("link", { name: "All Meetings" }).first().click();
  await expect(page).toHaveURL(/\/login\?next=%2Fmeetings/);
  await expect(page.getByText("Your session has expired")).toBeVisible();
});
