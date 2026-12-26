import type { MeetingListParams } from "@/types/meeting";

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
    stats: () => [...queryKeys.meetings.all, "stats"] as const,
    details: () => [...queryKeys.meetings.all, "detail"] as const,
    detail: (id: string) => [...queryKeys.meetings.details(), id] as const,
    // Nested under the detail key, so removing a deleted meeting's detail removes these too.
    status: (id: string) => [...queryKeys.meetings.detail(id), "status"] as const,
    transcript: (id: string) => [...queryKeys.meetings.detail(id), "transcript"] as const,
    audio: (id: string) => [...queryKeys.meetings.detail(id), "audio"] as const,
  },
};
