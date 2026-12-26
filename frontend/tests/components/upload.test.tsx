import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { MeetingDetailView } from "@/components/meetings/meeting-detail-view";
import { UploadRecordingForm } from "@/components/meetings/upload-recording-form";

import { navigation } from "../navigation-mock";
import { fail, meeting, mockApi, ok, renderWithProviders, signIn } from "../utils";
import { audioFile, mockXhr } from "../xhr-mock";

const created = meeting({ title: "Weekly sync 2026-12-01" });
const queued = { ...created, status: "queued", has_recording: true, original_filename: "Weekly_sync_2026-12-01.m4a" };
// `applyAccept: false`: let the test pick files the input's `accept` would hide, as drag-and-drop can.
const user = () => userEvent.setup({ applyAccept: false });

describe("upload page form", () => {
  it("creates the meeting, uploads the recording and opens the meeting", async () => {
    signIn();
    const calls = mockApi((c) => (c.method === "POST" && c.url.pathname === "/api/v1/meetings" ? { status: 201, body: ok(created) } : undefined));
    const uploads = mockXhr(() => ({ status: 202, body: ok(queued) }));
    renderWithProviders(<UploadRecordingForm />);

    await user().upload(screen.getByLabelText("Recording"), audioFile("Weekly_sync_2026-12-01.m4a", 4096, "audio/x-m4a"));
    expect(screen.getByText("Weekly_sync_2026-12-01.m4a")).toBeInTheDocument();
    expect(screen.getByLabelText("Title")).toHaveValue("Weekly sync 2026-12-01"); // filled from the file name

    await user().click(screen.getByRole("button", { name: "Upload and transcribe" }));
    await waitFor(() => expect(navigation.router.push).toHaveBeenCalledWith(`/meetings/${created.id}`));
    expect(calls[0].body).toEqual({
      title: "Weekly sync 2026-12-01",
      description: null,
      language: "auto",
      expected_speakers: null,
    });
    expect(uploads).toHaveLength(1);
    expect(uploads[0].url).toBe(`http://api.test/api/v1/meetings/${created.id}/upload`);
  });

  it("requires a supported recording before calling the API", async () => {
    signIn();
    const calls = mockApi(() => undefined);
    renderWithProviders(<UploadRecordingForm />);

    await user().type(screen.getByLabelText("Title"), "Planning");
    await user().click(screen.getByRole("button", { name: "Upload and transcribe" }));
    expect(await screen.findByText("Choose a recording to upload.")).toBeInTheDocument();

    await user().upload(screen.getByLabelText("Recording"), audioFile("notes.txt", 10, "text/plain"));
    expect(screen.getByText(/Unsupported file type/)).toBeInTheDocument();
    expect(screen.queryByText("notes.txt")).not.toBeInTheDocument();
    expect(calls).toHaveLength(0);
  });

  it("shows a rejected file on the file field and reuses the meeting when retrying", async () => {
    signIn();
    const calls = mockApi((c) => {
      if (c.method === "POST") return { status: 201, body: ok(created) };
      if (c.method === "PATCH") return { body: ok(created) };
      return undefined;
    });
    let attempt = 0;
    mockXhr(() =>
      ++attempt === 1
        ? { status: 415, body: fail("UNSUPPORTED_RECORDING_FORMAT", "The file's contents don't match a .mp3 recording") }
        : { status: 202, body: ok(queued) },
    );
    renderWithProviders(<UploadRecordingForm />);

    await user().upload(screen.getByLabelText("Recording"), audioFile("fake.mp3"));
    await user().click(screen.getByRole("button", { name: "Upload and transcribe" }));
    expect(await screen.findByText("The file's contents don't match a .mp3 recording")).toBeInTheDocument();
    expect(navigation.router.push).not.toHaveBeenCalled();

    await user().upload(screen.getByLabelText("Recording"), audioFile("real.mp3"));
    await user().click(screen.getByRole("button", { name: "Upload and transcribe" }));
    await waitFor(() => expect(navigation.router.push).toHaveBeenCalledWith(`/meetings/${created.id}`));
    // One meeting: created once, then updated on the retry.
    expect(calls.map((c) => c.method)).toEqual(["POST", "PATCH"]);
  });
});

describe("meeting page recording panel", () => {
  it("uploads a recording to a pending meeting and shows it as being processed", async () => {
    signIn();
    navigation.params = { meetingId: created.id };
    mockApi((c) => (c.method === "GET" && c.url.pathname === `/api/v1/meetings/${created.id}` ? { body: ok(created) } : { body: ok({ items: [], total: 0, page: 1, page_size: 20, pages: 0 }) }));
    mockXhr(() => ({ status: 202, body: ok(queued) }));
    renderWithProviders(<MeetingDetailView />);

    expect(await screen.findByText("Upload the recording")).toBeInTheDocument();
    await user().upload(screen.getByLabelText("Recording"), audioFile());
    await user().click(screen.getByRole("button", { name: "Upload and transcribe" }));

    expect(await screen.findByText("Processing your recording")).toBeInTheDocument();
    expect(screen.queryByText("Upload the recording")).not.toBeInTheDocument();
    expect(screen.getAllByText("Queued").length).toBeGreaterThan(0);
  });

  it("offers a new upload after a failure and none while processing", async () => {
    signIn();
    navigation.params = { meetingId: created.id };
    let current: Record<string, unknown> = { ...queued, status: "failed", processing_error: "No audio track found" };
    mockApi(() => ({ body: ok(current) }));
    const { unmount } = renderWithProviders(<MeetingDetailView />);
    expect(await screen.findByText("Upload the recording again")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Processing failedNo audio track found");
    unmount();

    current = { ...queued, status: "transcribing" };
    renderWithProviders(<MeetingDetailView />);
    expect(await screen.findByText("Processing your recording")).toBeInTheDocument();
    expect(screen.queryByLabelText("Recording")).not.toBeInTheDocument();
  });
});
