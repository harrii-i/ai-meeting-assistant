"use client";

import { Upload } from "lucide-react";
import Link from "next/link";

import { RecentMeetings } from "@/components/dashboard/recent-meetings";
import { StatsOverview } from "@/components/dashboard/stats-overview";
import { NewMeetingButton } from "@/components/meetings/new-meeting-button";
import { PageHeader } from "@/components/shared/page-header";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useCurrentUser } from "@/hooks/use-user";
import { ROUTES } from "@/lib/constants";

export function DashboardView() {
  const { data: user } = useCurrentUser();
  const firstName = user?.full_name.split(/\s+/)[0];

  return (
    <div className="space-y-8">
      <PageHeader
        title={user ? `Welcome back, ${firstName}` : <Skeleton className="h-8 w-56" />}
        description="Turn meeting recordings into transcripts, summaries and action items."
        actions={
          <>
            <Link href={ROUTES.upload} className={buttonVariants({ variant: "outline" })}>
              <Upload aria-hidden /> Upload recording
            </Link>
            <NewMeetingButton />
          </>
        }
      />
      <StatsOverview />
      <RecentMeetings />
    </div>
  );
}
