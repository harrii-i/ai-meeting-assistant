/** Mirrors backend `MeetingStatus`. */
export const MEETING_STATUSES = [
  "pending",
  "uploading",
  "queued",
  "processing",
  "transcribing",
  "aligning",
  "diarizing",
  "summarizing",
  "completed",
  "failed",
  "cancelled",
] as const;

export type MeetingStatus = (typeof MEETING_STATUSES)[number];

/** Mirrors backend `MeetingRead`. */
export interface Meeting {
  id: string;
  title: string;
  description: string | null;
  original_filename: string | null;
  /** Bytes. */
  file_size: number | null;
  /** Seconds. */
  duration: number | null;
  /** Detected (or confirmed) language. */
  language: string | null;
  /** Language chosen by the user; null = auto-detect. */
  requested_language: string | null;
  expected_speakers: number | null;
  status: MeetingStatus;
  processing_error: string | null;
  has_recording: boolean;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

/** Mirrors backend `MeetingListItem`. */
export interface MeetingListItem extends Meeting {
  speaker_count: number;
  action_item_count: number;
  summary_preview: string | null;
}

/** Mirrors backend `MeetingStats` (`GET /meetings/stats`). */
export interface MeetingStats {
  total: number;
  completed: number;
  /** Uploading, queued or anywhere in the processing pipeline. */
  in_progress: number;
  failed: number;
  /** Sum of all recording durations, in seconds. */
  total_duration_seconds: number;
}

export type MeetingSortField = "created_at" | "updated_at" | "title";
export type SortOrder = "asc" | "desc";

/** Query parameters of `GET /meetings` (backend rejects unknown ones). */
export interface MeetingListParams {
  page?: number;
  page_size?: number;
  search?: string;
  status?: MeetingStatus[];
  sort_by?: MeetingSortField;
  sort_order?: SortOrder;
}

export interface MeetingCreateInput {
  title: string;
  description?: string | null;
  /** ISO 639 code, or "auto" for detection. */
  language?: string;
  /** Diarization hint (1–20); omit if unknown. */
  expected_speakers?: number | null;
}

export interface MeetingUpdateInput {
  title?: string;
  description?: string | null;
  /** ISO 639 code, or "auto" for detection. Rejected while the recording is processing. */
  language?: string;
  /** Rejected while the recording is processing; null clears it. */
  expected_speakers?: number | null;
}
