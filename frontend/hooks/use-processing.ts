"use client";

import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { IN_PROGRESS_STATUSES } from "@/lib/constants";
import { queryKeys } from "@/lib/query-keys";
import { ApiError } from "@/services/api-client";
import * as processingService from "@/services/processing-service";
import type { Meeting } from "@/types/meeting";
import type { ProcessingStatus } from "@/types/processing";

/** Polling interval when live updates can't be streamed. */
export const POLL_INTERVAL_MS = 3_000;
/** Consecutive stream failures before falling back to polling. */
const MAX_STREAM_FAILURES = 3;
const reconnectDelay = (failures: number) => Math.min(1_000 * 2 ** failures, 10_000);

function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => (clearTimeout(timer), resolve()), { once: true });
  });
}

/** Copy a status update into the cached meeting, and refresh what depends on it when it settles. */
function applyStatus(queryClient: QueryClient, id: string, status: ProcessingStatus) {
  queryClient.setQueryData<ProcessingStatus>(queryKeys.meetings.status(id), status);
  const previous = queryClient.getQueryData<Meeting>(queryKeys.meetings.detail(id));
  if (!previous || previous.status === status.status) return;
  queryClient.setQueryData<Meeting>(queryKeys.meetings.detail(id), {
    ...previous,
    status: status.status,
    processing_error: status.processing_error,
    duration: status.duration ?? previous.duration,
  });
  if (!IN_PROGRESS_STATUSES.includes(status.status)) {
    // Settled: completed_at, language etc. changed too, and lists/stats count by status.
    void queryClient.invalidateQueries({ queryKey: queryKeys.meetings.detail(id), exact: true });
    void queryClient.invalidateQueries({ queryKey: queryKeys.meetings.lists() });
    void queryClient.invalidateQueries({ queryKey: queryKeys.meetings.stats() });
  }
}

/**
 * The meeting's processing status (stages, errors). While the recording is in the pipeline,
 * updates arrive live over server-sent events and are copied into the meeting's cache entry;
 * if streaming keeps failing, the status is polled every few seconds instead.
 */
export function useProcessingStatus(
  id: string,
  meeting: Meeting | undefined,
  { enabled = true }: { enabled?: boolean } = {},
) {
  const queryClient = useQueryClient();
  const inProgress = enabled && !!meeting && IN_PROGRESS_STATUSES.includes(meeting.status);
  const [polling, setPolling] = useState(false);

  const query = useQuery({
    queryKey: queryKeys.meetings.status(id),
    enabled: enabled && !!meeting,
    queryFn: async ({ signal }) => {
      const status = await processingService.getProcessingStatus(id, signal);
      applyStatus(queryClient, id, status);
      return status;
    },
    refetchInterval: inProgress && polling ? POLL_INTERVAL_MS : false,
  });

  useEffect(() => {
    if (!inProgress) return;
    const controller = new AbortController();
    const { signal } = controller;
    void (async () => {
      let failures = 0;
      while (!signal.aborted) {
        try {
          for await (const event of processingService.streamProcessingStatus(id, signal)) {
            failures = 0;
            setPolling(false);
            if (event.type === "deleted") {
              void queryClient.invalidateQueries({ queryKey: queryKeys.meetings.detail(id), exact: true });
              return;
            }
            applyStatus(queryClient, id, event.status);
          }
          // The server ends the stream when processing settles; this effect then stops (inProgress
          // turns false). Ending while still in progress means a dropped connection: reopen it.
        } catch (error) {
          if (signal.aborted) return;
          // 404: the meeting is gone, 401: signed out — neither gets better by retrying.
          if (error instanceof ApiError && (error.status === 404 || error.status === 401)) return;
          failures += 1;
          if (failures >= MAX_STREAM_FAILURES) setPolling(true);
        }
        await sleep(reconnectDelay(failures), signal);
      }
    })();
    return () => controller.abort();
  }, [id, inProgress, queryClient]);

  return query;
}

function useApplyMeeting() {
  const queryClient = useQueryClient();
  return (meeting: Meeting) => {
    queryClient.setQueryData<Meeting>(queryKeys.meetings.detail(meeting.id), meeting);
    return Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.meetings.status(meeting.id) }),
      queryClient.invalidateQueries({ queryKey: queryKeys.meetings.lists() }),
      queryClient.invalidateQueries({ queryKey: queryKeys.meetings.stats() }),
    ]);
  };
}

export function useRetryProcessing() {
  const applyMeeting = useApplyMeeting();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => processingService.retryProcessing(id),
    onSuccess: applyMeeting,
    onError: (_error, id) => queryClient.invalidateQueries({ queryKey: queryKeys.meetings.detail(id) }),
  });
}

export function useCancelProcessing() {
  const applyMeeting = useApplyMeeting();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => processingService.cancelProcessing(id),
    onSuccess: applyMeeting,
    // 409 NOTHING_TO_CANCEL: it finished or failed meanwhile, so show the real state.
    onError: (_error, id) => queryClient.invalidateQueries({ queryKey: queryKeys.meetings.detail(id) }),
  });
}

export function useTranscript(id: string, { enabled = true }: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: queryKeys.meetings.transcript(id),
    queryFn: ({ signal }) => processingService.getTranscript(id, signal),
    enabled,
    staleTime: Infinity, // a completed transcript doesn't change until the recording is replaced
  });
}

/** A playable URL for the meeting's audio. Its token lasts an hour, so it's renewed well before. */
export function useAudioUrl(id: string, { enabled = true }: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: queryKeys.meetings.audio(id),
    queryFn: () => processingService.getAudioUrl(id),
    enabled,
    staleTime: 45 * 60_000,
    refetchOnWindowFocus: false,
  });
}
