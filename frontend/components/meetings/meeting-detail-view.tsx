"use client";

import { Bot, FileText, ListChecks, Pencil, ScrollText, Trash2 } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { DeleteMeetingDialog } from "@/components/meetings/delete-meeting-dialog";
import { MeetingDialog } from "@/components/meetings/meeting-dialog";
import { MeetingNotFound } from "@/components/meetings/meeting-not-found";
import { MeetingOverview } from "@/components/meetings/meeting-overview";
import { TranscriptView } from "@/components/meetings/transcript-view";
import { PageHeader } from "@/components/shared/page-header";
import { ErrorState } from "@/components/shared/states";
import { StatusBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useMeeting } from "@/hooks/use-meetings";
import { useProcessingStatus } from "@/hooks/use-processing";
import { ROUTES } from "@/lib/constants";
import { formatDate } from "@/lib/format";
import { ApiError } from "@/services/api-client";

/** Tabs reserved for later phases; shown disabled so the layout won't change when they arrive. */
const FUTURE_TABS = [
  { value: "summary", label: "Summary", icon: FileText },
  { value: "action-items", label: "Action items", icon: ListChecks },
  { value: "chat", label: "AI chat", icon: Bot },
];

function DetailSkeleton() {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading meeting">
      <div className="space-y-2">
        <Skeleton className="h-8 w-72 max-w-full" />
        <Skeleton className="h-4 w-40" />
      </div>
      <Skeleton className="h-8 w-96 max-w-full" />
      <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
        <Skeleton className="h-64" />
        <Skeleton className="h-64" />
      </div>
    </div>
  );
}

export function MeetingDetailView() {
  const { meetingId } = useParams<{ meetingId: string }>();
  const router = useRouter();
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  // Stop observing the meeting while it is being deleted, so removing it from the cache
  // can't trigger a refetch of a resource that no longer exists before we navigate away.
  const [removing, setRemoving] = useState(false);
  const { data: meeting, error, isPending, refetch } = useMeeting(meetingId, { enabled: !removing });
  // Live processing updates (also keep the cached meeting's status current).
  const { data: status } = useProcessingStatus(meetingId, meeting, { enabled: !removing });
  const [tab, setTab] = useState("overview");

  if (error) {
    // 404: missing or someone else's; 422: not a valid id. Both are "not found" to the user.
    if (error instanceof ApiError && (error.status === 404 || error.status === 422)) return <MeetingNotFound />;
    return <ErrorState error={error} onRetry={() => void refetch()} />;
  }
  // Also covers the moment after deletion, when the query is disabled and emptied before navigation.
  if (isPending || !meeting) return <DetailSkeleton />;

  const transcriptReady = meeting.status === "completed";
  // A re-upload takes the transcript away: fall back to the overview.
  const activeTab = tab === "transcript" && !transcriptReady ? "overview" : tab;

  return (
    <div className="space-y-6">
      <PageHeader
        title={meeting.title}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <StatusBadge status={meeting.status} />
            <span>Created {formatDate(meeting.created_at)}</span>
          </span>
        }
        actions={
          <>
            <Button variant="outline" onClick={() => setEditing(true)}>
              <Pencil aria-hidden /> Edit
            </Button>
            <Button variant="destructive" onClick={() => setDeleting(true)}>
              <Trash2 aria-hidden /> Delete
            </Button>
          </>
        }
      />
      <Tabs value={activeTab} onValueChange={(value) => setTab(String(value))}>
        <div className="-mx-4 overflow-x-auto px-4 sm:mx-0 sm:px-0">
          <TabsList>
            <TabsTrigger value="overview">Overview</TabsTrigger>
            <TabsTrigger
              value="transcript"
              disabled={!transcriptReady}
              title={transcriptReady ? undefined : "Available once the recording is processed"}
            >
              <ScrollText aria-hidden /> Transcript
            </TabsTrigger>
            {FUTURE_TABS.map(({ value, label, icon: Icon }) => (
              <TabsTrigger key={value} value={value} disabled title="Available in a later release">
                <Icon aria-hidden /> {label}
              </TabsTrigger>
            ))}
          </TabsList>
        </div>
        <TabsContent value="overview" className="pt-4">
          <MeetingOverview meeting={meeting} status={status} onOpenTranscript={() => setTab("transcript")} />
        </TabsContent>
        {transcriptReady && (
          <TabsContent value="transcript" className="pt-4">
            <TranscriptView meeting={meeting} />
          </TabsContent>
        )}
      </Tabs>
      <MeetingDialog mode="edit" meeting={meeting} open={editing} onOpenChange={setEditing} />
      <DeleteMeetingDialog
        meeting={meeting}
        open={deleting}
        onOpenChange={setDeleting}
        onDeleteStart={() => setRemoving(true)}
        onDeleteFailed={() => setRemoving(false)}
        onDeleted={() => router.replace(ROUTES.meetings)}
      />
    </div>
  );
}
