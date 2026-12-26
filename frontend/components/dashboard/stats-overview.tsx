"use client";

import { CheckCircle2, Clock, ListVideo, Loader } from "lucide-react";

import { StatsCard } from "@/components/dashboard/stats-card";
import { ErrorState } from "@/components/shared/states";
import { useMeetingStats } from "@/hooks/use-meetings";
import { formatDuration } from "@/lib/format";

/**
 * Counts and total recorded time come from one aggregate request (`GET /meetings/stats`).
 * Until some recording has been processed there is no duration to add up, so recorded time
 * is shown as unavailable rather than as "0s".
 */
export function StatsOverview() {
  const { data: stats, isPending, isError, error, refetch } = useMeetingStats();

  if (isError && !stats) {
    return <ErrorState error={error} onRetry={() => void refetch()} title="Couldn't load statistics" />;
  }

  const recordedSeconds = stats?.total_duration_seconds ?? 0;

  return (
    <section aria-label="Statistics" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <StatsCard label="Total meetings" icon={ListVideo} value={stats?.total} loading={isPending} />
      <StatsCard label="Completed" icon={CheckCircle2} value={stats?.completed} loading={isPending} />
      <StatsCard
        label="Processing"
        icon={Loader}
        value={stats?.in_progress}
        loading={isPending}
        hint="Queued or in the pipeline"
      />
      <StatsCard
        label="Recorded time"
        icon={Clock}
        loading={isPending}
        value={recordedSeconds > 0 ? formatDuration(recordedSeconds) : <span className="text-muted-foreground">—</span>}
        hint={recordedSeconds > 0 ? "Across all recordings" : "Available once recordings are processed"}
      />
    </section>
  );
}
