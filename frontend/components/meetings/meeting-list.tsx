"use client";

import type { ReactNode } from "react";

import { MeetingCard } from "@/components/meetings/meeting-card";
import { ErrorState } from "@/components/shared/states";
import { Skeleton } from "@/components/ui/skeleton";
import type { MeetingListItem } from "@/types/meeting";

export function MeetingListSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-3" aria-busy="true" aria-label="Loading meetings">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-center gap-3 rounded-xl border p-4">
          <Skeleton className="hidden size-10 rounded-lg sm:block" />
          <div className="flex-1 space-y-2">
            <Skeleton className="h-4 w-1/3" />
            <Skeleton className="h-3 w-2/3" />
          </div>
        </div>
      ))}
    </div>
  );
}

/** Renders loading / error / empty / list states for a set of meetings. */
export function MeetingList({
  meetings,
  isPending,
  error,
  onRetry,
  empty,
  skeletonRows,
}: {
  meetings: MeetingListItem[] | undefined;
  isPending: boolean;
  error: unknown;
  onRetry: () => void;
  empty: ReactNode;
  skeletonRows?: number;
}) {
  if (isPending) return <MeetingListSkeleton rows={skeletonRows} />;
  if (error && !meetings) return <ErrorState error={error} onRetry={onRetry} />;
  if (!meetings?.length) return <>{empty}</>;
  return (
    <ul className="space-y-3" aria-label="Meetings">
      {meetings.map((meeting) => (
        <li key={meeting.id}>
          <MeetingCard meeting={meeting} />
        </li>
      ))}
    </ul>
  );
}
