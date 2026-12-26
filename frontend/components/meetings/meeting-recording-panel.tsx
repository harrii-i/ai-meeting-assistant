"use client";

import { CheckCircle2, Hourglass, Loader2, ScrollText, Upload } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { CancelProcessingButton } from "@/components/meetings/processing-actions";
import { ProcessingStages } from "@/components/meetings/processing-stages";
import { RecordingPicker } from "@/components/meetings/recording-picker";
import { UploadProgress } from "@/components/meetings/upload-progress";
import { FormField } from "@/components/shared/form-field";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useRecordingUpload } from "@/hooks/use-recording-upload";
import { IN_PROGRESS_STATUSES, STAGE_LABELS, UPLOADABLE_STATUSES } from "@/lib/constants";
import { errorMessage, isAbortError } from "@/lib/errors";
import { validateRecordingFile } from "@/lib/validations/recording";
import type { Meeting } from "@/types/meeting";
import type { ProcessingStatus } from "@/types/processing";

/** The recording area of a meeting's overview: upload, processing progress, or done. */
export function MeetingRecordingPanel({
  meeting,
  status,
  onOpenTranscript,
}: {
  meeting: Meeting;
  /** Live processing status (stages); undefined while loading. */
  status?: ProcessingStatus;
  onOpenTranscript?: () => void;
}) {
  if (UPLOADABLE_STATUSES.includes(meeting.status)) return <RecordingUploadCard meeting={meeting} />;
  const stages = status?.job?.stages ?? [];
  if (IN_PROGRESS_STATUSES.includes(meeting.status)) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Hourglass className="size-4 text-primary" aria-hidden /> Processing your recording
          </CardTitle>
          <CardDescription>
            {meeting.status === "queued"
              ? "Waiting for a free worker. It starts automatically."
              : "This page updates as each step finishes."}{" "}
            You can leave this page; processing continues.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {stages.length > 0 && <ProcessingStages stages={stages} />}
          <div className="flex justify-end">
            <CancelProcessingButton meetingId={meeting.id} />
          </div>
        </CardContent>
      </Card>
    );
  }
  const skipped = stages.filter((s) => s.state === "skipped" && s.reason);
  return (
    <Notice icon={<CheckCircle2 className="size-5" aria-hidden />} title="Transcript ready">
      The recording has been transcribed. A summary, action items and AI chat will follow in a later release.
      {skipped.map((s) => (
        <span key={s.stage} className="mt-1 block text-xs">
          {STAGE_LABELS[s.stage]} was skipped: {s.reason}.
        </span>
      ))}
      {onOpenTranscript && (
        <Button className="mt-4" onClick={onOpenTranscript}>
          <ScrollText aria-hidden /> View transcript
        </Button>
      )}
    </Notice>
  );
}

function Notice({ icon, title, children }: { icon: React.ReactNode; title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col items-center gap-3 rounded-xl border border-dashed px-6 py-12 text-center">
      <span className="flex size-11 items-center justify-center rounded-full bg-primary/10 text-primary">{icon}</span>
      <h2 className="font-medium">{title}</h2>
      <div className="max-w-md text-sm text-muted-foreground">{children}</div>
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
