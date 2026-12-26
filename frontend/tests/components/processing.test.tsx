import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { MeetingDetailView } from "@/components/meetings/meeting-detail-view";
import { queryKeys } from "@/lib/query-keys";
import type { ProcessingStatus, StageRead } from "@/types/processing";

import { navigation } from "../navigation-mock";

const toast = vi.hoisted(() => Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }));
vi.mock("sonner", async (original) => ({ ...(await original<typeof import("sonner")>()), toast }));
import { fail, meeting, mockApi, ok, renderWithProviders, signIn, sse, type Call } from "../utils";

const ID = "22222222-2222-2222-2222-222222222222";
const path = (suffix = "") => `/api/v1/meetings/${ID}${suffix}`;
const is = (c: Call, method: string, suffix = "") => c.method === method && c.url.pathname === path(suffix);

const STAGES = ["validating", "extracting_audio", "normalizing", "transcribing", "aligning", "diarizing", "persisting"];

function stages(done: number, extra: Partial<Record<string, Partial<StageRead>>> = {}): StageRead[] {
  return STAGES.map((stage, i) => ({
    stage,
    state: i < done ? "completed" : i === done ? "running" : "pending",
    seconds: i < done ? 1.5 : null,
    reason: null,
    ...extra[stage],
  })) as StageRead[];
}

function status(meetingStatus: string, stageList: StageRead[] | null = null): ProcessingStatus {
  return {
    meeting_id: ID,
    status: meetingStatus as ProcessingStatus["status"],
    processing_error: null,
    duration: 12,
    job: stageList && {
      id: "job-1",
      status: meetingStatus === "completed" ? "completed" : "running",
      current_stage: null,
      retry_count: 0,
      attempts: 1,
      stages: stageList,
      created_at: "2026-11-05T09:00:00Z",
      started_at: "2026-11-05T09:00:01Z",
      completed_at: null,
    },
  };
}

const transcript = {
  meeting_id: ID,
  language: "en",
  duration: 12,
  speakers: [
    { id: "s1", speaker_identifier: "SPEAKER_00", display_name: "Speaker 1" },
    { id: "s2", speaker_identifier: "SPEAKER_01", display_name: "Speaker 2" },
  ],
  segments: [
    { id: "g1", segment_index: 0, start_time: 0.2, end_time: 5, text: "Good morning everyone.", confidence: 0.9, speaker_id: "s1", words: [] },
    { id: "g2", segment_index: 1, start_time: 65.4, end_time: 70, text: "Thanks, let's begin.", confidence: 0.8, speaker_id: "s2", words: [] },
  ],
};

describe("live processing status", () => {
  it("shows each stage as it happens, then opens the transcript when done", async () => {
    signIn("tok");
    navigation.params = { meetingId: ID };
    let current = meeting({ status: "transcribing", has_recording: true, original_filename: "sync.m4a" });
    let push: ((event: string, data: unknown) => void) | null = null;
    const calls = mockApi((c) => {
      if (is(c, "GET")) return { body: ok(current) };
      if (is(c, "GET", "/status")) return { body: ok(status("transcribing", stages(3))) };
      if (is(c, "GET", "/events")) {
        const encoder = new TextEncoder();
        const body = new ReadableStream<Uint8Array>({
          start(controller) {
            push = (event, data) => controller.enqueue(encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
            push("status", status("transcribing", stages(3)));
          },
        });
        return new Response(body, { headers: { "Content-Type": "text/event-stream" } });
      }
      if (is(c, "GET", "/transcript")) return { body: ok(transcript) };
      if (is(c, "POST", "/audio-url")) return { body: ok({ url: "http://api.test/audio?token=t", expires_at: "2026-11-05T10:00:00Z" }) };
      return { body: ok({ items: [], total: 0, page: 1, page_size: 20, pages: 0 }) };
    });
    const { queryClient } = renderWithProviders(<MeetingDetailView />);

    const list = await screen.findByRole("list", { name: "Processing stages" });
    expect(within(list).getAllByRole("listitem").map((li) => li.dataset.state)).toEqual([
      "completed", "completed", "completed", "running", "pending", "pending", "pending",
    ]);
    expect(within(list).getByText("Transcribing")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Transcript" })).toHaveAttribute("aria-disabled", "true");
    const stream = calls.find((c) => is(c, "GET", "/events"))!;
    expect(stream.headers.Authorization).toBe("Bearer tok");

    act(() => push!("status", status("diarizing", stages(5))));
    await waitFor(() => expect(screen.getAllByText("Identifying speakers").length).toBeGreaterThan(0));
    expect(queryClient.getQueryData<{ status: string }>(queryKeys.meetings.detail(ID))?.status).toBe("diarizing");

    current = meeting({ status: "completed", has_recording: true, completed_at: "2026-11-05T09:05:00Z", language: "en" });
    act(() =>
      push!("status", status("completed", stages(7, { diarizing: { state: "skipped", reason: "it isn't set up on this server" } }))),
    );
    expect(await screen.findByText("Transcript ready")).toBeInTheDocument();
    expect(screen.getByText("Identifying speakers was skipped: it isn't set up on this server.")).toBeInTheDocument();
    // Settling refetches the meeting (completed_at etc.); lists and stats are invalidated too.
    await waitFor(() => expect(calls.filter((c) => is(c, "GET")).length).toBeGreaterThan(1));
    expect(queryClient.getQueryState(queryKeys.meetings.stats())).toBeUndefined(); // not mounted: nothing to refetch
    await waitFor(() => expect(stream.signal?.aborted).toBe(true)); // the stream is closed once settled

    await userEvent.click(screen.getByRole("button", { name: "View transcript" }));
    expect(screen.getByRole("tab", { name: "Transcript" })).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByText("Good morning everyone.")).toBeInTheDocument();
  });

  it("falls back to polling when streaming keeps failing", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    signIn();
    navigation.params = { meetingId: ID };
    let statusCalls = 0;
    const calls = mockApi((c) => {
      if (is(c, "GET")) return { body: ok(meeting({ status: statusCalls > 2 ? "completed" : "queued", has_recording: true })) };
      if (is(c, "GET", "/status")) return { body: ok(status(++statusCalls > 2 ? "completed" : "queued", stages(0))) };
      if (is(c, "GET", "/events")) return { status: 503, body: fail("SERVICE_UNAVAILABLE") };
      return { body: ok({ items: [], total: 0, page: 1, page_size: 20, pages: 0 }) };
    });
    renderWithProviders(<MeetingDetailView />);
    expect(await screen.findByText("Processing your recording")).toBeInTheDocument();

    await act(() => vi.advanceTimersByTimeAsync(2_000 + 4_000 + 100)); // reconnect backoff: 2 s, 4 s
    expect(calls.filter((c) => is(c, "GET", "/events"))).toHaveLength(3);
    await act(() => vi.advanceTimersByTimeAsync(3_000 * 2 + 100)); // two polls
    expect(await screen.findByText("Transcript ready")).toBeInTheDocument();
  });
});

describe("cancel and retry", () => {
  it("cancels processing, then processes the recording again", async () => {
    signIn();
    navigation.params = { meetingId: ID };
    let current = meeting({ status: "queued", has_recording: true });
    const calls = mockApi((c) => {
      if (is(c, "GET")) return { body: ok(current) };
      if (is(c, "GET", "/status")) return { body: ok(status(current.status as string, stages(0))) };
      if (is(c, "GET", "/events")) return sse([{ event: "status", data: status(current.status as string, stages(0)) }], { signal: c.signal });
      if (is(c, "POST", "/cancel")) return { body: ok((current = meeting({ status: "cancelled", has_recording: true }))) };
      if (is(c, "POST", "/retry")) return { body: ok((current = meeting({ status: "queued", has_recording: true }))) };
      return { body: ok({ items: [], total: 0, page: 1, page_size: 20, pages: 0 }) };
    });
    renderWithProviders(<MeetingDetailView />);

    await userEvent.click(await screen.findByRole("button", { name: "Cancel processing" }));
    expect(await screen.findByText("Processing was cancelled")).toBeInTheDocument();
    expect(toast).toHaveBeenCalledWith("Processing cancelled.");
    expect(screen.getByText("Upload the recording again")).toBeInTheDocument();
    expect(calls.filter((c) => is(c, "POST", "/cancel"))).toHaveLength(1);

    await userEvent.click(screen.getByRole("button", { name: "Process again" }));
    expect(await screen.findByText("Processing your recording")).toBeInTheDocument();
    expect(calls.filter((c) => is(c, "POST", "/retry"))).toHaveLength(1);
    expect(toast.success).toHaveBeenCalledWith("Processing queued again.");
  });

  it("explains a failure and offers a retry that may be refused", async () => {
    signIn();
    navigation.params = { meetingId: ID };
    mockApi((c) => {
      if (is(c, "GET")) return { body: ok(meeting({ status: "failed", has_recording: true, processing_error: "No speech." })) };
      if (is(c, "GET", "/status")) return { body: ok(status("failed")) };
      if (is(c, "POST", "/retry")) return { status: 409, body: fail("MEETING_PROCESSING", "busy") };
      return { body: ok({ items: [], total: 0, page: 1, page_size: 20, pages: 0 }) };
    });
    renderWithProviders(<MeetingDetailView />);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("No speech.");
    await userEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("This meeting's recording is already being processed."));
  });
});

describe("transcript", () => {
  function completed(body: unknown) {
    signIn();
    navigation.params = { meetingId: ID };
    return mockApi((c) => {
      if (is(c, "GET")) return { body: ok(meeting({ status: "completed", has_recording: true, language: "en" })) };
      if (is(c, "GET", "/status")) return { body: ok(status("completed", stages(7))) };
      if (is(c, "GET", "/transcript")) return { body: ok(body) };
      if (is(c, "POST", "/audio-url")) return { body: ok({ url: "http://api.test/audio?token=t", expires_at: "2026-11-05T10:00:00Z" }) };
      return undefined;
    });
  }

  it("shows speakers and timestamps that seek the audio", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
    completed(transcript);
    renderWithProviders(<MeetingDetailView />);
    await userEvent.click(await screen.findByRole("tab", { name: "Transcript" }));

    const rows = within(await screen.findByRole("list", { name: "Transcript" })).getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("0:00Speaker 1Good morning everyone.");
    expect(rows[1]).toHaveTextContent("1:05Speaker 2Thanks, let's begin.");
    expect(screen.getByText("2 speakers")).toBeInTheDocument();
    const audio = await screen.findByLabelText<HTMLAudioElement>("Meeting audio");
    expect(audio).toHaveAttribute("src", "http://api.test/audio?token=t");

    await userEvent.click(screen.getByRole("button", { name: "Play from 1:05" }));
    expect(audio.currentTime).toBeCloseTo(65.4);
    expect(play).toHaveBeenCalled();
  });

  it("says so when no speech was found", async () => {
    completed({ ...transcript, speakers: [], segments: [] });
    renderWithProviders(<MeetingDetailView />);
    await userEvent.click(await screen.findByRole("tab", { name: "Transcript" }));
    expect(await screen.findByText("No speech found")).toBeInTheDocument();
  });
});
