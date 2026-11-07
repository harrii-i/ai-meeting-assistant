import { FileAudio, ListVideo } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { NewMeetingButton } from "@/components/meetings/new-meeting-button";
import { PageHeader } from "@/components/shared/page-header";
import { buttonVariants } from "@/components/ui/button";
import { ROUTES } from "@/lib/constants";

export const metadata: Metadata = { title: "Upload recording" };

/** Intentional placeholder: recording upload and processing arrive with the transcription engine. */
export default function UploadPage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Upload recording" description="Add an audio or video recording of a meeting." />
      <section className="flex flex-col items-center gap-4 rounded-xl border border-dashed px-6 py-16 text-center">
        <span className="flex size-12 items-center justify-center rounded-full bg-muted text-muted-foreground">
          <FileAudio className="size-6" aria-hidden />
        </span>
        <div className="space-y-1">
          <h2 className="font-medium">Recording uploads are coming soon</h2>
          <p className="mx-auto max-w-md text-sm text-muted-foreground">
            Uploading and transcribing recordings will be available when recording processing is implemented. In
            the meantime you can create meeting workspaces; recordings will be attached to them.
          </p>
        </div>
        <div className="flex flex-wrap justify-center gap-2">
          <NewMeetingButton />
          <Link href={ROUTES.meetings} className={buttonVariants({ variant: "outline" })}>
            <ListVideo aria-hidden /> View meetings
          </Link>
        </div>
      </section>
    </div>
  );
}
