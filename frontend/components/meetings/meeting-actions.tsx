"use client";

import { ExternalLink, MoreHorizontal, Pencil, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { DeleteMeetingDialog } from "@/components/meetings/delete-meeting-dialog";
import { MeetingDialog } from "@/components/meetings/meeting-dialog";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { ROUTES } from "@/lib/constants";
import type { Meeting } from "@/types/meeting";

/** Open / Edit / Delete menu for a meeting card or row. */
export function MeetingActions({ meeting }: { meeting: Meeting }) {
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger
          render={<Button variant="ghost" size="icon-sm" aria-label={`Actions for ${meeting.title}`} />}
        >
          <MoreHorizontal aria-hidden />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-44">
          <DropdownMenuItem render={<Link href={ROUTES.meeting(meeting.id)} />}>
            <ExternalLink aria-hidden /> Open
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => setEditing(true)}>
            <Pencil aria-hidden /> Edit
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="destructive" onClick={() => setDeleting(true)}>
            <Trash2 aria-hidden /> Delete
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <MeetingDialog mode="edit" meeting={meeting} open={editing} onOpenChange={setEditing} />
      <DeleteMeetingDialog meeting={meeting} open={deleting} onOpenChange={setDeleting} />
    </>
  );
}
