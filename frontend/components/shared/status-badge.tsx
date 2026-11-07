import { STATUS_META, TONE_CLASSES } from "@/lib/constants";
import { cn } from "@/lib/utils";
import type { MeetingStatus } from "@/types/meeting";

export function StatusBadge({ status, className }: { status: MeetingStatus; className?: string }) {
  const meta = STATUS_META[status];
  return (
    <span
      className={cn(
        "inline-flex h-5 shrink-0 items-center gap-1.5 rounded-full px-2 text-xs font-medium whitespace-nowrap",
        TONE_CLASSES[meta.tone],
        className,
      )}
    >
      <span className="size-1.5 rounded-full bg-current" aria-hidden />
      {meta.label}
    </span>
  );
}
