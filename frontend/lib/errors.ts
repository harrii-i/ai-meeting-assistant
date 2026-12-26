import type { FieldValues, Path, UseFormSetError } from "react-hook-form";

import { ApiError } from "@/services/api-client";

/** Friendly copy for codes where the backend message is too terse or too technical for end users. */
const MESSAGES: Record<string, string> = {
  NETWORK_ERROR: "Unable to reach the server. Check your connection and try again.",
  TIMEOUT: "The server took too long to respond. Please try again.",
  INVALID_CREDENTIALS: "Incorrect email or password.",
  EMAIL_ALREADY_REGISTERED: "An account with this email already exists. Try signing in instead.",
  RATE_LIMITED: "Too many attempts. Please wait a minute and try again.",
  INTERNAL_SERVER_ERROR: "Something went wrong on our side. Please try again.",
  MEETING_NOT_FOUND: "This meeting doesn't exist or you don't have access to it.",
  ACCOUNT_INACTIVE: "This account has been deactivated.",
  MEETING_PROCESSING: "This meeting's recording is already being processed.",
  PROCESSING_UNAVAILABLE: "The recording was saved, but processing couldn't start. Please try again in a moment.",
  NOTHING_TO_CANCEL: "Processing has already finished.",
  NOTHING_TO_RETRY: "There's nothing to process again.",
  RECORDING_REQUIRED: "Upload a recording first.",
  RECORDING_ALREADY_PROCESSED: "This recording has already been transcribed.",
  TRANSCRIPT_NOT_READY: "The transcript isn't ready yet.",
  AUDIO_NOT_AVAILABLE: "The audio for this meeting isn't available.",
};

export function errorMessage(error: unknown, fallback = "Something went wrong. Please try again."): string {
  if (error instanceof ApiError) {
    if (error.status === 401 && !MESSAGES[error.code]) return "Your session has expired. Please sign in again.";
    return MESSAGES[error.code] ?? error.message ?? fallback;
  }
  return fallback;
}

/**
 * Map a backend 422 onto form fields (`loc: ["body", "<field>"]`). Returns true if
 * at least one field error was applied, so the caller can skip a generic toast.
 */
export function applyServerErrors<T extends FieldValues>(
  error: unknown,
  setError: UseFormSetError<T>,
  fields: readonly Path<T>[],
): boolean {
  if (!(error instanceof ApiError)) return false;
  let applied = false;
  for (const issue of error.validationIssues) {
    const field = issue.loc[0] === "body" ? issue.loc[1] : undefined;
    if (typeof field === "string" && (fields as readonly string[]).includes(field)) {
      setError(field as Path<T>, { type: "server", message: issue.message.replace(/^Value error, /, "") });
      applied = true;
    }
  }
  return applied;
}

/** An upload or request the user (or an unmount) cancelled — not an error to report. */
export function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}
