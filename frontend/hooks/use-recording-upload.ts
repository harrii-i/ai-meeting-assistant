"use client";

import { useEffect, useRef, useState } from "react";

import { useUploadRecording } from "@/hooks/use-meetings";
import type { Meeting } from "@/types/meeting";

/**
 * Upload a recording with progress and cancellation. While an upload runs, closing or reloading
 * the tab asks for confirmation; leaving the page in-app cancels the upload.
 */
export function useRecordingUpload() {
  const upload = useUploadRecording();
  const [progress, setProgress] = useState<number | null>(null);
  const controller = useRef<AbortController | null>(null);
  const uploading = progress !== null;

  useEffect(() => {
    if (!uploading) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [uploading]);

  useEffect(() => () => controller.current?.abort(), []);

  async function start(id: string, file: File): Promise<Meeting> {
    controller.current = new AbortController();
    setProgress(0);
    try {
      return await upload.mutateAsync({ id, file, onProgress: setProgress, signal: controller.current.signal });
    } finally {
      controller.current = null;
      setProgress(null);
    }
  }

  return { start, cancel: () => controller.current?.abort(), progress, uploading };
}
