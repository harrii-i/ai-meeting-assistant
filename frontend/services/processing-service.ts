import { apiData, apiStream } from "@/services/api-client";
import { readServerSentEvents } from "@/lib/sse";
import type { Meeting } from "@/types/meeting";
import type { ProcessingStatus } from "@/types/processing";
import type { AudioUrl, Transcript } from "@/types/transcript";

const base = (id: string) => `/meetings/${encodeURIComponent(id)}`;

/** GET /meetings/{id}/status — the meeting's status and its latest job's stages. */
export function getProcessingStatus(id: string, signal?: AbortSignal): Promise<ProcessingStatus> {
  return apiData<ProcessingStatus>(`${base(id)}/status`, { signal });
}

/** POST /meetings/{id}/retry — queue the stored recording again; 409 if processing or already done. */
export function retryProcessing(id: string): Promise<Meeting> {
  return apiData<Meeting>(`${base(id)}/retry`, { method: "POST" });
}

/** POST /meetings/{id}/cancel — stop queued or running processing; 409 NOTHING_TO_CANCEL otherwise. */
export function cancelProcessing(id: string): Promise<Meeting> {
  return apiData<Meeting>(`${base(id)}/cancel`, { method: "POST" });
}

/** GET /meetings/{id}/transcript — 409 TRANSCRIPT_NOT_READY until processing completes. */
export function getTranscript(id: string, signal?: AbortSignal): Promise<Transcript> {
  return apiData<Transcript>(`${base(id)}/transcript`, { signal });
}

/** POST /meetings/{id}/audio-url — a URL `<audio>` can play (carries a token; expires in an hour). */
export function getAudioUrl(id: string): Promise<AudioUrl> {
  return apiData<AudioUrl>(`${base(id)}/audio-url`, { method: "POST" });
}

export type StatusStreamEvent = { type: "status"; status: ProcessingStatus } | { type: "deleted" };

/**
 * GET /meetings/{id}/events — live status as server-sent events: the current status first,
 * then every change. The server ends the stream once processing settles (or the meeting is
 * deleted); a stream that ends any other way should be reopened by the caller.
 */
export async function* streamProcessingStatus(id: string, signal?: AbortSignal): AsyncGenerator<StatusStreamEvent> {
  const response = await apiStream(`${base(id)}/events`, { signal });
  if (!response.body) throw new Error("Streaming responses aren't supported here");
  for await (const { event, data } of readServerSentEvents(response.body)) {
    if (event === "status") yield { type: "status", status: JSON.parse(data) as ProcessingStatus };
    else if (event === "deleted") yield { type: "deleted" };
  }
}
