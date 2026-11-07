"use client";

import { Plus } from "lucide-react";
import { useState, type ComponentProps } from "react";

import { MeetingDialog } from "@/components/meetings/meeting-dialog";
import { Button } from "@/components/ui/button";

export function NewMeetingButton({ variant, label = "New meeting" }: { variant?: ComponentProps<typeof Button>["variant"]; label?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant={variant} onClick={() => setOpen(true)}>
        <Plus aria-hidden /> {label}
      </Button>
      <MeetingDialog mode="create" open={open} onOpenChange={setOpen} />
    </>
  );
}
