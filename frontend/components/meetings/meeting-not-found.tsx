import { ArrowLeft, FileQuestion } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/shared/states";
import { buttonVariants } from "@/components/ui/button";
import { ROUTES } from "@/lib/constants";

/** Same view whether the meeting doesn't exist or belongs to someone else (the API doesn't distinguish). */
export function MeetingNotFound() {
  return (
    <EmptyState
      icon={FileQuestion}
      title="Meeting not found"
      description="This meeting doesn't exist, was deleted, or you don't have access to it."
      action={
        <Link href={ROUTES.meetings} className={buttonVariants({ variant: "outline" })}>
          <ArrowLeft aria-hidden /> Back to meetings
        </Link>
      }
      className="py-20"
    />
  );
}
