"use client";

import { Loader2, RotateCcw, XCircle } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { useCancelProcessing, useRetryProcessing } from "@/hooks/use-processing";
import { errorMessage } from "@/lib/errors";

export function RetryProcessingButton({ meetingId, label = "Try again" }: { meetingId: string; label?: string }) {
  const retry = useRetryProcessing();
  return (
    <Button
      size="sm"
      variant="outline"
      disabled={retry.isPending}
      // mutateAsync, not mutate's callbacks: success unmounts this button (the meeting is queued
      // again), and callbacks passed to mutate don't run after an unmount.
      onClick={() =>
        retry.mutateAsync(meetingId).then(
          () => toast.success("Processing queued again."),
          (error: unknown) => toast.error(errorMessage(error)),
        )
      }
    >
      {retry.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <RotateCcw aria-hidden />}
      {label}
    </Button>
  );
}

export function CancelProcessingButton({ meetingId }: { meetingId: string }) {
  const cancel = useCancelProcessing();
  return (
    <Button
      size="sm"
      variant="outline"
      disabled={cancel.isPending}
      // mutateAsync: success unmounts this button, and mutate's callbacks don't run after an unmount.
      onClick={() =>
        cancel.mutateAsync(meetingId).then(
          () => toast("Processing cancelled."),
          (error: unknown) => toast.error(errorMessage(error)),
        )
      }
    >
      {cancel.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <XCircle aria-hidden />}
      Cancel processing
    </Button>
  );
}
