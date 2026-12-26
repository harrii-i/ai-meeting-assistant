import { MAX_UPLOAD_BYTES, MAX_UPLOAD_MB, RECORDING_EXTENSIONS } from "@/lib/constants";

export function fileExtension(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot).toLowerCase() : "";
}

/** File name without its extension, as a default meeting title. */
export function titleFromFileName(name: string): string {
  const dot = name.lastIndexOf(".");
  return (dot > 0 ? name.slice(0, dot) : name).replace(/[_]+/g, " ").trim();
}

/**
 * Client-side checks mirroring the backend (extension and size), so obvious mistakes are caught
 * before a long upload. The server still verifies the file's contents.
 */
export function validateRecordingFile(file: File): string | null {
  if (!(RECORDING_EXTENSIONS as readonly string[]).includes(fileExtension(file.name))) {
    return `Unsupported file type. Use ${RECORDING_EXTENSIONS.join(", ")}.`;
  }
  if (file.size === 0) return "This file is empty.";
  if (file.size > MAX_UPLOAD_BYTES) return `Recordings can be at most ${MAX_UPLOAD_MB} MB.`;
  return null;
}
