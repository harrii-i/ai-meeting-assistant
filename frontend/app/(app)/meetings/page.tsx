import type { Metadata } from "next";
import { Suspense } from "react";

import { MeetingListSkeleton } from "@/components/meetings/meeting-list";
import { MeetingsView } from "@/components/meetings/meetings-view";

export const metadata: Metadata = { title: "Meetings" };

export default function MeetingsPage() {
  // MeetingsView reads its filters from the URL, so it renders behind Suspense.
  return (
    <Suspense fallback={<MeetingListSkeleton rows={6} />}>
      <MeetingsView />
    </Suspense>
  );
}
