import type { MeetingListParams, MeetingStatus } from "@/types/meeting";

/**
 * Query-key factory. Hierarchical so one `invalidateQueries({ queryKey: queryKeys.meetings.all })`
 * refreshes every list, stat and detail after a mutation.
 */
export const queryKeys = {
  health: ["health"] as const,
  user: {
    me: ["user", "me"] as const,
  },
  meetings: {
    all: ["meetings"] as const,
    lists: () => [...queryKeys.meetings.all, "list"] as const,
    list: (params: MeetingListParams) => [...queryKeys.meetings.lists(), params] as const,
    count: (statuses: readonly MeetingStatus[]) => [...queryKeys.meetings.all, "count", [...statuses]] as const,
    details: () => [...queryKeys.meetings.all, "detail"] as const,
    detail: (id: string) => [...queryKeys.meetings.details(), id] as const,
  },
};
