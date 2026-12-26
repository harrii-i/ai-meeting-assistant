"use client";

import { CheckCircle2, Hourglass, Loader2, Upload } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { RecordingPicker } from "@/components/meetings/recording-picker";
import { UploadProgress } from "@/components/meetings/upload-progress";
import { FormField } from "@/components/shared/form-field";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useRecordingUpload } from "@/hooks/use-recording-upload";
import { IN_PROGRESS_STATUSES, UPLOADABLE_STATUSES } from "@/lib/constants";
import { errorMessage, isAbortError } from "@/lib/errors";
import { validateRecordingFile } from "@/lib/validations/recording";
import type { Meeting } from "@/types/meeting";

/** The recording area of a meeting's overview: upload, waiting for processing, or done. */
export function MeetingRecordingPanel({ meeting }: { meeting: Meeting }) {
  if (UPLOADABLE_STATUSES.includes(meeting.status)) return <RecordingUploadCard meeting={meeting} />;
  if (IN_PROGRESS_STATUSES.includes(meeting.status)) {
    return (
      <Notice icon={<Hourglass className="size-5" aria-hidden />} title="Your recording is being processed">
        {meeting.status === "queued"
          ? "It's in the queue and will be transcribed automatically. You can leave this page."
          : "Transcription is under way. You can leave this page."}{" "}
        The transcript will appear here when it’s ready.
      </Notice>
    );
  }
  return (
    <Notice icon={<CheckCircle2 className="size-5" aria-hidden />} title="Recording processed">
      The transcript, summary, action items and AI chat for this meeting will appear here.
    </Notice>
  );
}

function Notice({ icon, title, children }: { icon: React.ReactNode; title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col items-center gap-3 rounded-xl border border-dashed px-6 py-12 text-center">
      <span className="flex size-11 items-center justify-center rounded-full bg-primary/10 text-primary">{icon}</span>
      <h2 className="font-medium">{title}</h2>
      <p className="max-w-md text-sm text-muted-foreground">{children}</p>
    </section>
  );
}

function RecordingUploadCard({ meeting }: { meeting: Meeting }) {
  const upload = useRecordingUpload();
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const replacing = meeting.has_recording;

  function selectFile(next: File) {
    const problem = validateRecordingFile(next);
    setError(problem);
    setFile(problem ? null : next);
  }

  async function submit() {
    if (!file) {
      setError("Choose a recording to upload.");
      return;
    }
    setError(null);
    try {
      await upload.start(meeting.id, file);
      setFile(null);
      toast.success("Recording uploaded. Processing has been queued.");
    } catch (failure) {
      if (isAbortError(failure)) toast("Upload cancelled");
      else setError(errorMessage(failure));
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{replacing ? "Upload the recording again" : "Upload the recording"}</CardTitle>
        <CardDescription>
          {replacing
            ? "Upload the same file to try again, or a different one to replace it."
            : "Add the meeting's audio or video. It's transcribed automatically after upload."}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <FormField label="Recording" error={error ?? undefined}>
          {(c) => (
            <RecordingPicker
              {...c}
              file={file}
              onSelect={selectFile}
              onClear={() => setFile(null)}
              disabled={upload.uploading}
            />
          )}
        </FormField>
        {upload.progress !== null && <UploadProgress fraction={upload.progress} onCancel={upload.cancel} />}
        <div className="flex justify-end">
          <Button onClick={() => void submit()} disabled={upload.uploading}>
            {upload.uploading ? <Loader2 className="animate-spin" aria-hidden /> : <Upload aria-hidden />}
            Upload and transcribe
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
