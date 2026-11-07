"use client";

import { ListVideo, SearchX, Upload } from "lucide-react";
import Link from "next/link";
import { useEffect } from "react";

import { MeetingFilters } from "@/components/meetings/meeting-filters";
import { MeetingList } from "@/components/meetings/meeting-list";
import { NewMeetingButton } from "@/components/meetings/new-meeting-button";
import { Pagination } from "@/components/meetings/pagination";
import { PageHeader } from "@/components/shared/page-header";
import { EmptyState } from "@/components/shared/states";
import { Button, buttonVariants } from "@/components/ui/button";
import { toApiParams, useMeetingListParams } from "@/hooks/use-meeting-list-params";
import { useMeetings } from "@/hooks/use-meetings";
import { ROUTES } from "@/lib/constants";

export function MeetingsView() {
  const { state, update, isFiltered, reset } = useMeetingListParams();
  const query = useMeetings(toApiParams(state));
  const page = query.data;

  // If the current page no longer exists (e.g. the last item on it was deleted), step back.
  useEffect(() => {
    if (page && page.pages > 0 && state.page > page.pages) update({ page: page.pages });
  }, [page, state.page, update]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Meetings"
        description="Every meeting in your workspace. Search, filter and open any of them."
        actions={<NewMeetingButton />}
      />
      <MeetingFilters state={state} onChange={update} />
      <div className={query.isPlaceholderData ? "opacity-60 transition-opacity" : undefined} aria-busy={query.isFetching}>
        <MeetingList
          meetings={page?.items}
          isPending={query.isPending}
          error={query.error}
          onRetry={() => void query.refetch()}
          skeletonRows={6}
          empty={
            isFiltered ? (
              <EmptyState
                icon={SearchX}
                title="No meetings match your filters"
                description="Try a different search term or status."
                action={
                  <Button variant="outline" size="sm" onClick={reset}>
                    Clear filters
                  </Button>
                }
              />
            ) : (
              <EmptyState
                icon={ListVideo}
                title="No meetings yet"
                description="Upload your first recording to get started, or create a meeting workspace now."
                action={
                  <div className="flex flex-wrap justify-center gap-2">
                    <Link href={ROUTES.upload} className={buttonVariants({ variant: "outline" })}>
                      <Upload aria-hidden /> Upload recording
                    </Link>
                    <NewMeetingButton />
                  </div>
                }
              />
            )
          }
        />
      </div>
      {page && (
        <Pagination
          page={state.page}
          pages={page.pages}
          total={page.total}
          disabled={query.isFetching}
          onPageChange={(p) => update({ page: p })}
        />
      )}
    </div>
  );
}
