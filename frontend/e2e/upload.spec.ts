import { expect, test } from "@playwright/test";

import { createMeetingsViaApi, registerViaApi, toneWav } from "./helpers";

// These tests need the transcription worker running (TRANSCRIPTION_ENGINE=fake): see docs/setup-guide.md.

test("upload a recording from the upload page", async ({ page }) => {
  await registerViaApi(page, "Uma Upload");
  await page.goto("/dashboard");
  await page.getByRole("link", { name: "Upload recording" }).first().click();
  await expect(page.getByRole("heading", { level: 1, name: "Upload recording" })).toBeVisible();

  // Rejected client-side before any upload.
  await page.getByLabel("Recording").setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("hi") });
  await expect(page.getByText(/Unsupported file type/)).toBeVisible();

  await page.getByLabel("Recording").setInputFiles(toneWav("Weekly_sync.wav"));
  await expect(page.getByText("Weekly_sync.wav")).toBeVisible();
  await expect(page.getByLabel("Title")).toHaveValue("Weekly sync");
  await page.getByRole("button", { name: "Upload and transcribe" }).click();

  await expect(page).toHaveURL(/\/meetings\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("heading", { level: 1, name: "Weekly sync" })).toBeVisible();
  // The worker picks it up and the page follows along live, without a reload.
  await expect(page.getByText("Transcript ready")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("tabpanel", { name: "Overview" }).getByText("Weekly_sync.wav")).toBeVisible();

  // Back on the upload page, the form starts over (Next keeps the visited page mounted).
  await page.goBack();
  await expect(page.getByLabel("Title")).toHaveValue("");
  await expect(page.getByText("Drag and drop a recording here")).toBeVisible();
});

test("upload a recording to an existing meeting, and the server's content check", async ({ page }) => {
  const user = await registerViaApi(page, "Mia Meeting");
  const [id] = await createMeetingsViaApi(page.request, user, ["Design review"]);
  await page.goto(`/meetings/${id}`);
  await expect(page.getByText("Upload the recording", { exact: true })).toBeVisible();

  // Right extension, wrong contents: only the server can tell.
  await page.getByLabel("Recording").setInputFiles({ name: "fake.mp3", mimeType: "audio/mpeg", buffer: Buffer.from("not audio at all") });
  await page.getByRole("button", { name: "Upload and transcribe" }).click();
  await expect(page.getByText("The file's contents don't match a .mp3 recording")).toBeVisible();

  await page.getByLabel("Recording").setInputFiles(toneWav("design-review.wav"));
  await page.getByRole("button", { name: "Upload and transcribe" }).click();
  await expect(page.getByText("Transcript ready")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("tabpanel", { name: "Overview" }).getByText("design-review.wav")).toBeVisible();
});
