import { apiData, apiUpload, type UploadOptions } from "@/services/api-client";
import type { Page } from "@/types/api";
import type {
  Meeting,
  MeetingCreateInput,
  MeetingListItem,
  MeetingListParams,
  MeetingStats,
  MeetingUpdateInput,
} from "@/types/meeting";

/** GET /meetings — paginated, searchable, filterable, sortable; scoped to the current user. */
export function getMeetings(params: MeetingListParams = {}, signal?: AbortSignal): Promise<Page<MeetingListItem>> {
  return apiData<Page<MeetingListItem>>("/meetings", {
    signal,
    query: {
      page: params.page,
      page_size: params.page_size,
      search: params.search?.trim() || undefined,
      status: params.status?.length ? params.status : undefined,
      sort_by: params.sort_by,
      sort_order: params.sort_order,
    },
  });
}

/** GET /meetings/stats — dashboard counts and total recorded time, computed in one query. */
export function getMeetingStats(signal?: AbortSignal): Promise<MeetingStats> {
  return apiData<MeetingStats>("/meetings/stats", { signal });
}

/** GET /meetings/{id} — 404 MEETING_NOT_FOUND for unknown ids and other users' meetings. */
export function getMeetingById(id: string, signal?: AbortSignal): Promise<Meeting> {
  return apiData<Meeting>(`/meetings/${encodeURIComponent(id)}`, { signal });
}

/** POST /meetings */
export function createMeeting(input: MeetingCreateInput): Promise<Meeting> {
  return apiData<Meeting>("/meetings", { method: "POST", json: input });
}

/** PATCH /meetings/{id} — partial; `null` clears the description. */
export function updateMeeting(id: string, input: MeetingUpdateInput): Promise<Meeting> {
  return apiData<Meeting>(`/meetings/${encodeURIComponent(id)}`, { method: "PATCH", json: input });
}

/** DELETE /meetings/{id} — 204, removes the meeting, its data and files. */
export async function deleteMeeting(id: string): Promise<void> {
  await apiData<null>(`/meetings/${encodeURIComponent(id)}`, { method: "DELETE" });
}

/**
 * POST /meetings/{id}/upload — multipart `file`; returns the meeting, now `queued`.
 * 413 RECORDING_TOO_LARGE, 415 UNSUPPORTED_RECORDING_FORMAT, 409 MEETING_PROCESSING /
 * RECORDING_ALREADY_PROCESSED, 503 PROCESSING_UNAVAILABLE (file kept, meeting marked failed).
 */
export function uploadRecording(id: string, file: File, options: UploadOptions = {}): Promise<Meeting> {
  const form = new FormData();
  form.append("file", file, file.name);
  return apiUpload<Meeting>(`/meetings/${encodeURIComponent(id)}/upload`, form, options);
}
