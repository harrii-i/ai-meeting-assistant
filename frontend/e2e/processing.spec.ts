import { expect, test } from "@playwright/test";

import { API_URL, createMeetingsViaApi, registerViaApi, toneWav } from "./helpers";

// Needs the transcription worker running with TRANSCRIPTION_ENGINE=fake (see docs/setup-guide.md).

test("a processed recording has a transcript with playable audio", async ({ page }) => {
  const user = await registerViaApi(page, "Tara Transcript");
  const [id] = await createMeetingsViaApi(page.request, user, ["Team sync"]);
  await page.goto(`/meetings/${id}`);
  await expect(page.getByRole("tab", { name: "Transcript" })).toBeDisabled();

  await page.getByLabel("Recording").setInputFiles(toneWav("team-sync.wav", 12));
  await page.getByRole("button", { name: "Upload and transcribe" }).click();
  await expect(page.getByText("Transcript ready")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("heading", { level: 1, name: "Team sync" })).toBeVisible();
  await expect(page.getByText("Completed").first()).toBeVisible();

  await page.getByRole("button", { name: "View transcript" }).click();
  const transcript = page.getByRole("list", { name: "Transcript" });
  await expect(transcript.getByRole("listitem")).toHaveCount(3); // 12 s / 5 s segments
  await expect(transcript.getByRole("listitem").nth(1)).toContainText("0:05");
  await expect(transcript.getByRole("listitem").nth(1)).toContainText("Placeholder segment 2.");

  // The audio URL carries its own token, so the <audio> element (and anyone with the link) can play it briefly.
  const audio = page.getByLabel("Meeting audio");
  const src = await audio.getAttribute("src");
  expect(src).toContain(`/meetings/${id}/audio?token=`);
  await expect.poll(() => audio.evaluate((el: HTMLAudioElement) => el.duration), { timeout: 10_000 }).toBeCloseTo(12, 0);
  const ranged = await page.request.get(src!, { headers: { Range: "bytes=0-43" } });
  expect(ranged.status()).toBe(206);
  expect((await ranged.body()).subarray(0, 4).toString("ascii")).toBe("RIFF");

  await page.getByRole("button", { name: "Play from 0:10" }).click();
  await expect.poll(() => audio.evaluate((el: HTMLAudioElement) => el.currentTime)).toBeGreaterThanOrEqual(10);
});

test("an unreadable recording fails with a reason and can be retried", async ({ page }) => {
  const user = await registerViaApi(page, "Rhea Retry");
  const [id] = await createMeetingsViaApi(page.request, user, ["Broken file"]);
  await page.goto(`/meetings/${id}`);

  // A valid MP3 signature passes the upload check; only decoding (in the worker) finds the problem.
  const broken = Buffer.concat([Buffer.from("ID3\x04\x00\x00\x00\x00\x00\x00", "latin1"), Buffer.alloc(4096)]);
  await page.getByLabel("Recording").setInputFiles({ name: "broken.mp3", mimeType: "audio/mpeg", buffer: broken });
  await page.getByRole("button", { name: "Upload and transcribe" }).click();

  const alert = page.getByRole("alert").filter({ hasText: "Processing failed" });
  await expect(alert).toBeVisible({ timeout: 30_000 });
  await expect(alert).toContainText("couldn't be read");
  await expect(page.getByText("Upload the recording again")).toBeVisible();

  await alert.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Processing queued again.")).toBeVisible();
  // Same file, same result: the retried job fails too, and the page shows it again.
  const retried = async () => {
    const resp = await page.request.get(`${API_URL}/meetings/${id}/status`, {
      headers: { Authorization: `Bearer ${user.accessToken}` },
    });
    const { status, job } = (await resp.json()).data;
    return `${status}/${job.retry_count}`;
  };
  await expect.poll(retried, { timeout: 30_000 }).toBe("failed/1");
  await expect(alert).toContainText("couldn't be read");
});
