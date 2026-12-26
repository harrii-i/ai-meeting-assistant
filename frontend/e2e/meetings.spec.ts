import { expect, test } from "@playwright/test";

import { createMeetingsViaApi, registerViaApi } from "./helpers";

test("dashboard shows real statistics, empty state and recent meetings", async ({ page }) => {
  const user = await registerViaApi(page, "Dana Dashboard");
  await page.goto("/dashboard");
  const stats = page.getByRole("region", { name: "Statistics" });
  await expect(stats.getByText("Total meetings")).toBeVisible();
  await expect(page.getByText("No meetings yet")).toBeVisible();
  await expect(page.getByRole("link", { name: "Upload recording" }).first()).toBeVisible();

  await createMeetingsViaApi(page.request, user, ["One", "Two", "Three", "Four", "Five", "Six"]);
  await page.reload();
  await expect(stats.locator("p.text-2xl").first()).toHaveText("6");
  const recent = page.getByRole("list", { name: "Meetings" });
  await expect(recent.getByRole("listitem")).toHaveCount(5);
  await expect(recent.getByRole("listitem").first()).toContainText("Six"); // newest first
  await expect(page.getByRole("link", { name: "View all (6)" })).toBeVisible();
});

test("create, view, edit and delete a meeting", async ({ page }) => {
  await registerViaApi(page, "Carl Create");
  await page.goto("/dashboard");

  await page.getByRole("button", { name: "New meeting" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Create meeting" }).click();
  await expect(dialog.getByText("Title is required")).toBeVisible();
  await dialog.getByLabel("Title").fill("Product Planning Meeting");
  await dialog.getByLabel("Description").fill("Discussion about upcoming product releases");
  await expect(dialog.getByRole("combobox", { name: "Spoken language" })).toHaveText(/Detect automatically/);
  await dialog.getByRole("button", { name: "Create meeting" }).click();

  // Lands on the new meeting's page
  await expect(page).toHaveURL(/\/meetings\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("heading", { level: 1, name: "Product Planning Meeting" })).toBeVisible();
  await expect(page.getByText("Upload the recording", { exact: true })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Transcript" })).toBeDisabled();
  await expect(page.getByLabel("breadcrumb").getByText("Product Planning Meeting")).toBeVisible();

  // Edit
  await page.getByRole("button", { name: "Edit" }).click();
  await page.getByRole("dialog").getByLabel("Title").fill("Q3 Roadmap Review");
  await page.getByRole("dialog").getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Q3 Roadmap Review" })).toBeVisible();
  await expect(page.getByText("Meeting updated")).toBeVisible();

  // Delete
  await page.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete meeting" }).click();
  await expect(page).toHaveURL(/\/meetings$/);
  await expect(page.getByText("No meetings yet")).toBeVisible();
});

test("unknown and malformed meeting ids show a not-found state", async ({ page }) => {
  await registerViaApi(page);
  await page.goto("/meetings/00000000-0000-0000-0000-000000000000");
  await expect(page.getByRole("heading", { name: "Meeting not found" })).toBeVisible();
  await page.goto("/meetings/not-a-uuid");
  await expect(page.getByRole("heading", { name: "Meeting not found" })).toBeVisible();
});

test("another user's meeting is not accessible", async ({ page, browser }) => {
  const owner = await registerViaApi(page, "Olivia Owner");
  const [id] = await createMeetingsViaApi(page.request, owner, ["Private board meeting"]);

  const other = await browser.newContext();
  const otherPage = await other.newPage();
  await registerViaApi(otherPage, "Mallory");
  await otherPage.goto(`/meetings/${id}`);
  await expect(otherPage.getByRole("heading", { name: "Meeting not found" })).toBeVisible();
  await expect(otherPage.getByText("Private board meeting")).toHaveCount(0);
  await other.close();
});

test("meetings list: search, filter, sort and pagination use the backend", async ({ page }) => {
  const user = await registerViaApi(page, "Lou List");
  const titles = Array.from({ length: 13 }, (_, i) => `Sync ${String(i + 1).padStart(2, "0")}`);
  await createMeetingsViaApi(page.request, user, [...titles, "Alpha planning"]);
  await page.goto("/meetings");
  const list = page.getByRole("list", { name: "Meetings" });

  // Pagination (12 per page, newest first)
  await expect(page.getByText("Page 1 of 2 · 14 meetings")).toBeVisible();
  await expect(list.getByRole("listitem")).toHaveCount(12);
  await expect(list.getByRole("listitem").first()).toContainText("Alpha planning");
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page).toHaveURL(/page=2/);
  await expect(list.getByRole("listitem")).toHaveCount(2);
  await expect(page.getByRole("button", { name: "Next" })).toBeDisabled();

  // Sorting resets to page 1 and is applied server-side
  await page.getByRole("combobox", { name: "Sort meetings" }).click();
  await page.getByRole("option", { name: "Oldest first" }).click();
  await expect(page).toHaveURL(/sort=oldest/);
  await expect(page).not.toHaveURL(/page=2/);
  await expect(list.getByRole("listitem").first()).toContainText("Sync 01");
  await page.getByRole("combobox", { name: "Sort meetings" }).click();
  await page.getByRole("option", { name: "Title A–Z" }).click();
  await expect(list.getByRole("listitem").first()).toContainText("Alpha planning");

  // Debounced search queries the API across all pages
  await page.getByRole("searchbox", { name: "Search meetings" }).last().fill("sync 1");
  await expect(page).toHaveURL(/search=sync\+1/);
  await expect(list.getByRole("listitem")).toHaveCount(4); // Sync 10–13
  await expect(page.getByText("Page 1 of 1 · 4 meetings")).toBeVisible();

  // Filters persist across navigation
  await list.getByRole("link").first().click();
  await expect(page).toHaveURL(/\/meetings\/[0-9a-f-]{36}$/);
  await page.goBack();
  await expect(page.getByRole("searchbox", { name: "Search meetings" }).last()).toHaveValue("sync 1");
  await expect(list.getByRole("listitem")).toHaveCount(4);

  // Status filter (all are pending; none completed)
  await page.getByRole("combobox", { name: "Filter by status" }).click();
  await page.getByRole("option", { name: "Completed" }).click();
  await expect(page.getByText("No meetings match your filters")).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(page).toHaveURL(/\/meetings$/);
  await expect(page.getByText("Page 1 of 2 · 14 meetings")).toBeVisible();

  // Header quick search
  await page.getByRole("search").getByRole("searchbox").fill("alpha");
  await page.keyboard.press("Enter");
  await expect(list.getByRole("listitem")).toHaveCount(1);

  // Delete from the list's action menu
  await list.getByRole("button", { name: "Actions for Alpha planning" }).click();
  await page.getByRole("menuitem", { name: "Delete" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete meeting" }).click();
  await expect(page.getByText("No meetings match your filters")).toBeVisible();
});
