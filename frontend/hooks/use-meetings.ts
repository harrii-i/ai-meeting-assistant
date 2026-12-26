"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { queryKeys } from "@/lib/query-keys";
import type { UploadOptions } from "@/services/api-client";
import * as meetingService from "@/services/meeting-service";
import type { Meeting, MeetingCreateInput, MeetingListParams, MeetingUpdateInput } from "@/types/meeting";

export function useMeetings(params: MeetingListParams) {
  return useQuery({
    queryKey: queryKeys.meetings.list(params),
    queryFn: ({ signal }) => meetingService.getMeetings(params, signal),
    // Keep showing the previous page while the next one loads (no flash on paging/filtering).
    placeholderData: keepPreviousData,
  });
}

/** Dashboard statistics from `GET /meetings/stats` (one aggregate query on the server). */
export function useMeetingStats() {
  return useQuery({
    queryKey: queryKeys.meetings.stats(),
    queryFn: ({ signal }) => meetingService.getMeetingStats(signal),
  });
}

export function useMeeting(id: string, { enabled = true }: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: queryKeys.meetings.detail(id),
    queryFn: ({ signal }) => meetingService.getMeetingById(id, signal),
    enabled,
  });
}

function useInvalidateMeetingLists() {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.meetings.lists() }),
      queryClient.invalidateQueries({ queryKey: queryKeys.meetings.stats() }),
    ]);
}

export function useCreateMeeting() {
  const queryClient = useQueryClient();
  const invalidateLists = useInvalidateMeetingLists();
  return useMutation({
    mutationFn: (input: MeetingCreateInput) => meetingService.createMeeting(input),
    onSuccess: (meeting) => {
      queryClient.setQueryData<Meeting>(queryKeys.meetings.detail(meeting.id), meeting);
      return invalidateLists();
    },
  });
}

export function useUpdateMeeting() {
  const queryClient = useQueryClient();
  const invalidateLists = useInvalidateMeetingLists();
  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: MeetingUpdateInput }) => meetingService.updateMeeting(id, input),
    onSuccess: (meeting) => {
      queryClient.setQueryData<Meeting>(queryKeys.meetings.detail(meeting.id), meeting);
      return invalidateLists();
    },
  });
}

export function useDeleteMeeting() {
  const queryClient = useQueryClient();
  const invalidateLists = useInvalidateMeetingLists();
  return useMutation({
    mutationFn: (id: string) => meetingService.deleteMeeting(id),
    onSuccess: (_data, id) => {
      // Drop the detail first so an open detail view doesn't refetch a now-404 resource.
      queryClient.removeQueries({ queryKey: queryKeys.meetings.detail(id) });
      return invalidateLists();
    },
  });
}

export function useUploadRecording() {
  const queryClient = useQueryClient();
  const invalidateLists = useInvalidateMeetingLists();
  return useMutation({
    mutationFn: ({ id, file, ...options }: { id: string; file: File } & UploadOptions) =>
      meetingService.uploadRecording(id, file, options),
    onSuccess: (meeting) => {
      queryClient.setQueryData<Meeting>(queryKeys.meetings.detail(meeting.id), meeting);
      return invalidateLists();
    },
    // A failed upload can still change the meeting (e.g. 503 marks it failed), so refetch it.
    onError: (_error, { id }) => queryClient.invalidateQueries({ queryKey: queryKeys.meetings.detail(id) }),
  });
}
