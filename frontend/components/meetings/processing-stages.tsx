import { CheckCircle2, Circle, CircleSlash, Loader2, XCircle } from "lucide-react";

import { STAGE_LABELS } from "@/lib/constants";
import { formatDuration } from "@/lib/format";
import type { StageRead, StageState } from "@/types/processing";

const ICONS: Record<StageState, React.ReactNode> = {
  pending: <Circle className="size-4 text-muted-foreground/60" aria-hidden />,
  running: <Loader2 className="size-4 animate-spin text-primary" aria-hidden />,
  completed: <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400" aria-hidden />,
  skipped: <CircleSlash className="size-4 text-muted-foreground" aria-hidden />,
  failed: <XCircle className="size-4 text-destructive" aria-hidden />,
};

const STATE_TEXT: Record<StageState, string> = {
  pending: "Waiting",
  running: "In progress",
  completed: "Done",
  skipped: "Skipped",
  failed: "Failed",
};

/** The pipeline's stages with their state; skipped stages say why. */
export function ProcessingStages({ stages }: { stages: StageRead[] }) {
  return (
    <ol className="space-y-2" aria-label="Processing stages">
      {stages.map(({ stage, state, seconds, reason }) => (
        <li key={stage} className="flex items-start gap-3 text-sm" data-state={state}>
          <span className="mt-0.5">{ICONS[state]}</span>
          <div className="min-w-0 flex-1">
            <div className="flex items-baseline justify-between gap-3">
              <span className={state === "pending" ? "text-muted-foreground" : undefined}>{STAGE_LABELS[stage]}</span>
              <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
                <span className="sr-only">{STATE_TEXT[state]}</span>
                {state === "completed" && seconds != null ? formatDuration(seconds) : null}
              </span>
            </div>
            {state === "skipped" && reason && <p className="text-xs text-muted-foreground">Skipped: {reason}</p>}
          </div>
        </li>
      ))}
    </ol>
  );
}
