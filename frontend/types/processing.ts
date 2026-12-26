import type { MeetingStatus } from "@/types/meeting";

/** Mirrors backend `ProcessingStage`, in pipeline order. */
export const PROCESSING_STAGES = [
  "validating",
  "extracting_audio",
  "normalizing",
  "transcribing",
  "aligning",
  "diarizing",
  "persisting",
] as const;

export type ProcessingStage = (typeof PROCESSING_STAGES)[number];
export type StageState = "pending" | "running" | "completed" | "skipped" | "failed";
export type JobStatus = "queued" | "running" | "completed" | "failed" | "cancelled";

/** Mirrors backend `StageRead`. */
export interface StageRead {
  stage: ProcessingStage;
  state: StageState;
  /** How long the stage took (or has taken so far). */
  seconds: number | null;
  /** Why the stage was skipped (`skipped` only). */
  reason: string | null;
}

/** Mirrors backend `ProcessingJobRead`. */
export interface ProcessingJob {
  id: string;
  status: JobStatus;
  current_stage: ProcessingStage | null;
  retry_count: number;
  attempts: number;
  /** Every pipeline stage, in order. */
  stages: StageRead[];
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

/** Mirrors backend `ProcessingStatusRead` (`GET /meetings/{id}/status` and the `status` event). */
export interface ProcessingStatus {
  meeting_id: string;
  status: MeetingStatus;
  processing_error: string | null;
  duration: number | null;
  /** The latest job; null before the first upload. */
  job: ProcessingJob | null;
}
