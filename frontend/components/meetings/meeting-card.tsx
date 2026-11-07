import { CalendarDays, Clock, FileAudio } from "lucide-react";
import Link from "next/link";

import { MeetingActions } from "@/components/meetings/meeting-actions";
import { StatusBadge } from "@/components/shared/status-badge";
import { ROUTES } from "@/lib/constants";
import { formatDate, formatDuration } from "@/lib/format";
import type { MeetingListItem } from "@/types/meeting";

/** One meeting row: title (links to details), description preview, metadata, status and actions. */
export function MeetingCard({ meeting }: { meeting: MeetingListItem }) {
  const duration = formatDuration(meeting.duration);
  return (
    <article className="group relative flex gap-3 rounded-xl border bg-card p-4 transition-colors hover:bg-accent/40 sm:items-center">
      <span className="hidden size-10 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground sm:flex">
        <FileAudio className="size-5" aria-hidden />
      </span>
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <h3 className="min-w-0 truncate font-medium">
            <Link href={ROUTES.meeting(meeting.id)} className="outline-none after:absolute after:inset-0 focus-visible:underline">
              {meeting.title}
            </Link>
          </h3>
          <StatusBadge status={meeting.status} />
        </div>
        {meeting.description && <p className="line-clamp-1 text-sm text-muted-foreground">{meeting.description}</p>}
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
          <span className="flex items-center gap-1">
            <CalendarDays className="size-3.5" aria-hidden />
            <time dateTime={meeting.created_at}>{formatDate(meeting.created_at)}</time>
          </span>
          {duration && (
            <span className="flex items-center gap-1">
              <Clock className="size-3.5" aria-hidden />
              {duration}
            </span>
          )}
        </p>
      </div>
      {/* Above the stretched link so the menu stays clickable. */}
      <div className="relative z-10 self-start sm:self-center">
        <MeetingActions meeting={meeting} />
      </div>
    </article>
  );
}
