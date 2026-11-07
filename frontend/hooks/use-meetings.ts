"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { IN_PROGRESS_STATUSES } from "@/lib/constants";
import { queryKeys } from "@/lib/query-keys";
import * as meetingService from "@/services/meeting-service";
import type { Meeting, MeetingCreateInput, MeetingListParams, MeetingStatus, MeetingUpdateInput } from "@/types/meeting";

export function useMeetings(params: MeetingListParams) {
  return useQuery({
    queryKey: queryKeys.meetings.list(params),
    queryFn: ({ signal }) => meetingService.getMeetings(params, signal),
    // Keep showing the previous page while the next one loads (no flash on paging/filtering).
    placeholderData: keepPreviousData,
  });
}

/** Number of meetings matching `statuses` (all meetings when empty). Uses `total` from a 1-item page. */
export function useMeetingCount(statuses: readonly MeetingStatus[] = []) {
  return useQuery({
    queryKey: queryKeys.meetings.count(statuses),
    queryFn: ({ signal }) =>
      meetingService.getMeetings({ page: 1, page_size: 1, status: [...statuses] }, signal).then((p) => p.total),
  });
}

/** Dashboard statistics derived from real list totals (no aggregate endpoint exists). */
export function useMeetingStats() {
  const total = useMeetingCount();
  const completed = useMeetingCount(["completed"]);
  const inProgress = useMeetingCount(IN_PROGRESS_STATUSES);
  const queries = [total, completed, inProgress];
  return {
    total: total.data,
    completed: completed.data,
    inProgress: inProgress.data,
    isPending: queries.some((q) => q.isPending),
    isError: queries.some((q) => q.isError),
    error: queries.find((q) => q.error)?.error ?? null,
    refetch: () => Promise.all(queries.map((q) => q.refetch())),
  };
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
      queryClient.invalidateQueries({ queryKey: [...queryKeys.meetings.all, "count"] }),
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
