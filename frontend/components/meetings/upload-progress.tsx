"use client";

import { Button } from "@/components/ui/button";

export function UploadProgress({ fraction, onCancel }: { fraction: number; onCancel?: () => void }) {
  const percent = Math.min(100, Math.round(fraction * 100));
  return (
    <div className="space-y-2" aria-live="polite">
      <div className="flex items-center justify-between text-sm">
        <span>{percent < 100 ? "Uploading…" : "Finishing up…"}</span>
        <span className="text-muted-foreground tabular-nums">{percent}%</span>
      </div>
      <div
        role="progressbar"
        aria-label="Upload progress"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        className="h-2 overflow-hidden rounded-full bg-muted"
      >
        <div className="h-full rounded-full bg-primary transition-[width]" style={{ width: `${percent}%` }} />
      </div>
      {onCancel && percent < 100 && (
        <Button type="button" variant="outline" size="sm" onClick={onCancel}>
          Cancel upload
        </Button>
      )}
    </div>
  );
}
