"use client";

import { ArrowRight, Upload } from "lucide-react";
import Link from "next/link";

import { MeetingList } from "@/components/meetings/meeting-list";
import { NewMeetingButton } from "@/components/meetings/new-meeting-button";
import { EmptyState } from "@/components/shared/states";
import { buttonVariants } from "@/components/ui/button";
import { useMeetings } from "@/hooks/use-meetings";
import { RECENT_MEETINGS_COUNT, ROUTES } from "@/lib/constants";

export function RecentMeetings() {
  const query = useMeetings({ page: 1, page_size: RECENT_MEETINGS_COUNT, sort_by: "created_at", sort_order: "desc" });
  const hasMore = (query.data?.total ?? 0) > RECENT_MEETINGS_COUNT;

  return (
    <section aria-labelledby="recent-meetings" className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 id="recent-meetings" className="text-lg font-semibold tracking-tight">
          Recent meetings
        </h2>
        {query.data && query.data.total > 0 && (
          <Link href={ROUTES.meetings} className={buttonVariants({ variant: "ghost", size: "sm" })}>
            View all{hasMore ? ` (${query.data.total})` : ""} <ArrowRight aria-hidden />
          </Link>
        )}
      </div>
      <MeetingList
        meetings={query.data?.items}
        isPending={query.isPending}
        error={query.error}
        onRetry={() => void query.refetch()}
        skeletonRows={3}
        empty={
          <EmptyState
            icon={Upload}
            title="No meetings yet"
            description="Upload your first recording to get started."
            action={
              <div className="flex flex-wrap justify-center gap-2">
                <Link href={ROUTES.upload} className={buttonVariants()}>
                  <Upload aria-hidden /> Upload recording
                </Link>
                <NewMeetingButton variant="outline" />
              </div>
            }
          />
        }
      />
    </section>
  );
}
