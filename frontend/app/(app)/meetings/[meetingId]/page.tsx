import type { Metadata } from "next";
import { Suspense } from "react";

import { MeetingDetailView } from "@/components/meetings/meeting-detail-view";
import { Skeleton } from "@/components/ui/skeleton";

export const metadata: Metadata = { title: "Meeting" };

export default function MeetingPage() {
  // The id is read on the client (useParams); data comes from the API with the user's token.
  return (
    <Suspense fallback={<Skeleton className="h-64" />}>
      <MeetingDetailView />
    </Suspense>
  );
}
