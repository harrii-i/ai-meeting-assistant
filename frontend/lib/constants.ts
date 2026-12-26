import type { MeetingSortField, MeetingStatus, SortOrder } from "@/types/meeting";
import type { ProcessingStage } from "@/types/processing";

export const APP_NAME = "MeetScribe";

export const ROUTES = {
  home: "/",
  login: "/login",
  register: "/register",
  dashboard: "/dashboard",
  meetings: "/meetings",
  meeting: (id: string) => `/meetings/${id}`,
  upload: "/upload",
  settings: "/settings",
} as const;

/** Statuses in which a recording is somewhere in the processing pipeline. */
export const IN_PROGRESS_STATUSES: MeetingStatus[] = [
  "uploading",
  "queued",
  "processing",
  "transcribing",
  "aligning",
  "diarizing",
  "summarizing",
];

type Tone = "neutral" | "progress" | "success" | "danger" | "muted";

export const STATUS_META: Record<MeetingStatus, { label: string; tone: Tone }> = {
  pending: { label: "Pending", tone: "neutral" },
  uploading: { label: "Uploading", tone: "progress" },
  queued: { label: "Queued", tone: "progress" },
  processing: { label: "Processing", tone: "progress" },
  transcribing: { label: "Transcribing", tone: "progress" },
  aligning: { label: "Aligning", tone: "progress" },
  diarizing: { label: "Identifying speakers", tone: "progress" },
  summarizing: { label: "Summarizing", tone: "progress" },
  completed: { label: "Completed", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "muted" },
};

export const TONE_CLASSES: Record<Tone, string> = {
  neutral: "bg-secondary text-secondary-foreground",
  progress: "bg-sky-500/10 text-sky-700 dark:text-sky-300",
  success: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  danger: "bg-destructive/10 text-destructive",
  muted: "bg-muted text-muted-foreground",
};

/**
 * Status filter options. Each maps onto real backend statuses (the API accepts
 * repeated `status` params), so "In progress" is a server-side filter too.
 */
export const STATUS_FILTERS = [
  { value: "all", label: "All statuses", statuses: [] },
  { value: "pending", label: "Pending", statuses: ["pending"] },
  { value: "in_progress", label: "In progress", statuses: IN_PROGRESS_STATUSES },
  { value: "completed", label: "Completed", statuses: ["completed"] },
  { value: "failed", label: "Failed", statuses: ["failed"] },
  { value: "cancelled", label: "Cancelled", statuses: ["cancelled"] },
] as const satisfies readonly { value: string; label: string; statuses: readonly MeetingStatus[] }[];

export type StatusFilterValue = (typeof STATUS_FILTERS)[number]["value"];

export const SORT_OPTIONS = [
  { value: "newest", label: "Newest first", sort_by: "created_at", sort_order: "desc" },
  { value: "oldest", label: "Oldest first", sort_by: "created_at", sort_order: "asc" },
  { value: "updated", label: "Recently updated", sort_by: "updated_at", sort_order: "desc" },
  { value: "title_asc", label: "Title A–Z", sort_by: "title", sort_order: "asc" },
  { value: "title_desc", label: "Title Z–A", sort_by: "title", sort_order: "desc" },
] as const satisfies readonly { value: string; label: string; sort_by: MeetingSortField; sort_order: SortOrder }[];

export type SortValue = (typeof SORT_OPTIONS)[number]["value"];

export const MEETINGS_PAGE_SIZE = 12;
export const RECENT_MEETINGS_COUNT = 5;
export const SEARCH_DEBOUNCE_MS = 350;

/** Statuses in which a (new) recording can be uploaded. Mirrors the backend's upload rules. */
export const UPLOADABLE_STATUSES: MeetingStatus[] = ["pending", "failed", "cancelled"];

/** Mirrors backend `ACCEPTED_EXTENSIONS` (app/services/media_formats.py). */
export const RECORDING_EXTENSIONS = [
  ".aac",
  ".flac",
  ".m4a",
  ".mkv",
  ".mov",
  ".mp3",
  ".mp4",
  ".oga",
  ".ogg",
  ".opus",
  ".wav",
  ".webm",
] as const;

/** Mirrors the backend's default `MAX_UPLOAD_SIZE_MB`. The server enforces the real limit (413). */
export const MAX_UPLOAD_MB = 500;
export const MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024;

/** Diarization hint. "auto" = unknown (sent as null). The backend accepts 1–20. */
export const EXPECTED_SPEAKER_OPTIONS = [
  { value: "auto", label: "Not sure" },
  ...Array.from({ length: 20 }, (_, i) => ({ value: String(i + 1), label: String(i + 1) })),
] as const satisfies readonly { value: string; label: string }[];

/** "auto" = automatic detection (backend stores it as null). Codes are ISO 639-1. */
export const LANGUAGE_OPTIONS = [
  { value: "auto", label: "Detect automatically" },
  { value: "en", label: "English" },
  { value: "es", label: "Spanish" },
  { value: "fr", label: "French" },
  { value: "de", label: "German" },
  { value: "it", label: "Italian" },
  { value: "pt", label: "Portuguese" },
  { value: "nl", label: "Dutch" },
  { value: "sv", label: "Swedish" },
  { value: "pl", label: "Polish" },
  { value: "ru", label: "Russian" },
  { value: "uk", label: "Ukrainian" },
  { value: "tr", label: "Turkish" },
  { value: "ar", label: "Arabic" },
  { value: "hi", label: "Hindi" },
  { value: "ta", label: "Tamil" },
  { value: "zh", label: "Chinese" },
  { value: "ja", label: "Japanese" },
  { value: "ko", label: "Korean" },
] as const;

export function languageLabel(code: string | null): string {
  if (!code) return "Auto-detect";
  return LANGUAGE_OPTIONS.find((o) => o.value === code)?.label ?? code;
}

/** Labels for the processing pipeline's stages, as the user sees them. */
export const STAGE_LABELS: Record<ProcessingStage, string> = {
  validating: "Checking the file",
  extracting_audio: "Extracting the audio",
  normalizing: "Preparing the audio",
  transcribing: "Transcribing",
  aligning: "Timing each word",
  diarizing: "Identifying speakers",
  persisting: "Saving the transcript",
};
