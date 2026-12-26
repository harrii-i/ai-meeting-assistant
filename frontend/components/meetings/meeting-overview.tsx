import { AlertTriangle } from "lucide-react";
import type { ReactNode } from "react";

import { MeetingRecordingPanel } from "@/components/meetings/meeting-recording-panel";
import { RetryProcessingButton } from "@/components/meetings/processing-actions";
import { StatusBadge } from "@/components/shared/status-badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { languageLabel } from "@/lib/constants";
import { formatDateTime, formatDuration, formatFileSize } from "@/lib/format";
import type { Meeting } from "@/types/meeting";
import type { ProcessingStatus } from "@/types/processing";

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[minmax(0,8rem)_1fr] gap-3 py-2 text-sm sm:grid-cols-[10rem_1fr]">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  );
}

const muted = (text: string) => <span className="text-muted-foreground">{text}</span>;

/** Why processing stopped (failed or cancelled), with a way to run it again on the stored recording. */
function ProcessingOutcome({ meeting }: { meeting: Meeting }) {
  if (meeting.status !== "failed" && meeting.status !== "cancelled") return null;
  const failed = meeting.status === "failed";
  return (
    <div
      role={failed ? "alert" : "status"}
      className={
        failed
          ? "flex gap-2 rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-sm"
          : "flex gap-2 rounded-xl border bg-muted/40 p-4 text-sm"
      }
    >
      <AlertTriangle className={failed ? "mt-0.5 size-4 shrink-0 text-destructive" : "mt-0.5 size-4 shrink-0"} aria-hidden />
      <div className="flex-1 space-y-2">
        <div>
          <p className={failed ? "font-medium text-destructive" : "font-medium"}>
            {failed ? "Processing failed" : "Processing was cancelled"}
          </p>
          <p className="text-muted-foreground">
            {failed ? (meeting.processing_error ?? "Something went wrong.") : "The recording is kept."}{" "}
            {meeting.has_recording && "You can process it again, or upload a different file below."}
          </p>
        </div>
        {meeting.has_recording && (
          <RetryProcessingButton meetingId={meeting.id} label={failed ? "Try again" : "Process again"} />
        )}
      </div>
    </div>
  );
}

export function MeetingOverview({
  meeting,
  status,
  onOpenTranscript,
}: {
  meeting: Meeting;
  status?: ProcessingStatus;
  onOpenTranscript?: () => void;
}) {
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
      <div className="space-y-4">
        <ProcessingOutcome meeting={meeting} />
        <Card>
          <CardHeader>
            <CardTitle>Description</CardTitle>
          </CardHeader>
          <CardContent>
            {meeting.description ? (
              <p className="text-sm whitespace-pre-wrap">{meeting.description}</p>
            ) : (
              <p className="text-sm text-muted-foreground">No description yet. Use “Edit” to add one.</p>
            )}
          </CardContent>
        </Card>
        <MeetingRecordingPanel meeting={meeting} status={status} onOpenTranscript={onOpenTranscript} />
      </div>
      <Card size="sm" className="h-fit">
        <CardHeader>
          <CardTitle>Details</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="divide-y">
            <Row label="Status">
              <StatusBadge status={meeting.status} />
            </Row>
            <Row label="Created">{formatDateTime(meeting.created_at)}</Row>
            <Row label="Last updated">{formatDateTime(meeting.updated_at)}</Row>
            {meeting.completed_at && <Row label="Completed">{formatDateTime(meeting.completed_at)}</Row>}
            <Row label="Language">{languageLabel(meeting.requested_language)}</Row>
            {meeting.language && <Row label="Detected language">{languageLabel(meeting.language)}</Row>}
            {meeting.expected_speakers != null && <Row label="Expected speakers">{meeting.expected_speakers}</Row>}
            <Row label="Recording">
              {meeting.has_recording ? (meeting.original_filename ?? "Uploaded") : muted("Not uploaded yet")}
            </Row>
            {meeting.file_size != null && <Row label="File size">{formatFileSize(meeting.file_size)}</Row>}
            {meeting.duration != null && <Row label="Duration">{formatDuration(meeting.duration)}</Row>}
          </dl>
        </CardContent>
      </Card>
    </div>
  );
}
