"use client";

import { Loader2 } from "lucide-react";
import { toast } from "sonner";

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { useDeleteMeeting } from "@/hooks/use-meetings";
import { errorMessage } from "@/lib/errors";
import type { Meeting } from "@/types/meeting";

export function DeleteMeetingDialog({
  meeting,
  open,
  onOpenChange,
  onDeleteStart,
  onDeleted,
  onDeleteFailed,
}: {
  meeting: Pick<Meeting, "id" | "title">;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Called before the request — e.g. a detail view stops observing the meeting it is deleting. */
  onDeleteStart?: () => void;
  onDeleted?: () => void;
  onDeleteFailed?: () => void;
}) {
  const deleteMeeting = useDeleteMeeting();

  function confirm() {
    onDeleteStart?.();
    deleteMeeting.mutate(meeting.id, {
      onSuccess: () => {
        toast.success("Meeting deleted");
        onOpenChange(false);
        onDeleted?.();
      },
      onError: (error) => {
        onDeleteFailed?.();
        toast.error(errorMessage(error));
      },
    });
  }

  return (
    <AlertDialog open={open} onOpenChange={(next) => !deleteMeeting.isPending && onOpenChange(next)}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete this meeting?</AlertDialogTitle>
          <AlertDialogDescription>
            “{meeting.title}” and everything attached to it — recording, transcript and notes — will be permanently
            deleted. This can&apos;t be undone.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel disabled={deleteMeeting.isPending}>Cancel</AlertDialogCancel>
          <AlertDialogAction variant="destructive" onClick={confirm} disabled={deleteMeeting.isPending}>
            {deleteMeeting.isPending && <Loader2 className="animate-spin" aria-hidden />}
            Delete meeting
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
