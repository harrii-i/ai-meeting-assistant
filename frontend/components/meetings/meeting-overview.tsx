import { AlertTriangle, Sparkles } from "lucide-react";
import type { ReactNode } from "react";

import { StatusBadge } from "@/components/shared/status-badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { languageLabel } from "@/lib/constants";
import { formatDateTime, formatDuration, formatFileSize } from "@/lib/format";
import type { Meeting } from "@/types/meeting";

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[minmax(0,8rem)_1fr] gap-3 py-2 text-sm sm:grid-cols-[10rem_1fr]">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  );
}

const muted = (text: string) => <span className="text-muted-foreground">{text}</span>;

export function MeetingOverview({ meeting }: { meeting: Meeting }) {
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
      <div className="space-y-4">
        {meeting.status === "failed" && meeting.processing_error && (
          <div role="alert" className="flex gap-2 rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-sm">
            <AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
            <div>
              <p className="font-medium text-destructive">Processing failed</p>
              <p className="text-muted-foreground">{meeting.processing_error}</p>
            </div>
          </div>
        )}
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
        <section className="flex flex-col items-center gap-3 rounded-xl border border-dashed px-6 py-12 text-center">
          <span className="flex size-11 items-center justify-center rounded-full bg-primary/10 text-primary">
            <Sparkles className="size-5" aria-hidden />
          </span>
          <h2 className="font-medium">Your meeting workspace is ready</h2>
          <p className="max-w-md text-sm text-muted-foreground">
            Audio transcription functionality will be available when recording processing is implemented. The
            transcript, summary, action items and AI chat for this meeting will appear here.
          </p>
        </section>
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
