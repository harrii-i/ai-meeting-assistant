"use client";

import { CheckCircle2, Clock, ListVideo, Loader } from "lucide-react";

import { StatsCard } from "@/components/dashboard/stats-card";
import { ErrorState } from "@/components/shared/states";
import { useMeetingStats } from "@/hooks/use-meetings";

/**
 * Counts come from real list totals (`GET /meetings?page_size=1&status=…`). Total recording
 * duration needs an aggregate the API doesn't offer yet (and no recording has a duration
 * until processing exists), so it is shown as unavailable rather than invented.
 */
export function StatsOverview() {
  const stats = useMeetingStats();

  if (stats.isError && stats.total === undefined) {
    return <ErrorState error={stats.error} onRetry={() => void stats.refetch()} title="Couldn't load statistics" />;
  }

  return (
    <section aria-label="Statistics" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <StatsCard label="Total meetings" icon={ListVideo} value={stats.total} loading={stats.isPending} />
      <StatsCard label="Completed" icon={CheckCircle2} value={stats.completed} loading={stats.isPending} />
      <StatsCard
        label="Processing"
        icon={Loader}
        value={stats.inProgress}
        loading={stats.isPending}
        hint="Queued or in the pipeline"
      />
      <StatsCard
        label="Recorded time"
        icon={Clock}
        value={<span className="text-muted-foreground">—</span>}
        hint="Available once recordings are processed"
      />
    </section>
  );
}
