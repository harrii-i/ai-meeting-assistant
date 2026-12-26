import { expect, test } from "@playwright/test";

import { createMeetingsViaApi, registerViaApi } from "./helpers";

/** A tiny file with a valid MP3 signature (ID3 tag). Decoding is the worker's job, not the upload's. */
const mp3 = (name = "Weekly_sync.mp3") => ({
  name,
  mimeType: "audio/mpeg",
  buffer: Buffer.concat([Buffer.from("ID3\x04\x00\x00\x00\x00\x00\x00", "latin1"), Buffer.alloc(4096)]),
});

test("upload a recording from the upload page", async ({ page }) => {
  await registerViaApi(page, "Uma Upload");
  await page.goto("/dashboard");
  await page.getByRole("link", { name: "Upload recording" }).first().click();
  await expect(page.getByRole("heading", { level: 1, name: "Upload recording" })).toBeVisible();

  // Rejected client-side before any upload.
  await page.getByLabel("Recording").setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("hi") });
  await expect(page.getByText(/Unsupported file type/)).toBeVisible();

  await page.getByLabel("Recording").setInputFiles(mp3());
  await expect(page.getByText("Weekly_sync.mp3")).toBeVisible();
  await expect(page.getByLabel("Title")).toHaveValue("Weekly sync");
  await page.getByRole("button", { name: "Upload and transcribe" }).click();

  await expect(page).toHaveURL(/\/meetings\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("heading", { level: 1, name: "Weekly sync" })).toBeVisible();
  await expect(page.getByText("Your recording is being processed")).toBeVisible();
  await expect(page.getByText("Queued").first()).toBeVisible();
  await expect(page.getByRole("tabpanel", { name: "Overview" }).getByText("Weekly_sync.mp3")).toBeVisible();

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

  await page.getByLabel("Recording").setInputFiles(mp3("design-review.mp3"));
  await page.getByRole("button", { name: "Upload and transcribe" }).click();
  await expect(page.getByText("Your recording is being processed")).toBeVisible();
  await expect(page.getByRole("tabpanel", { name: "Overview" }).getByText("design-review.mp3")).toBeVisible();
});
