import type { Metadata } from "next";

import { UploadRecordingForm } from "@/components/meetings/upload-recording-form";
import { PageHeader } from "@/components/shared/page-header";

export const metadata: Metadata = { title: "Upload recording" };

export default function UploadPage() {
  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <PageHeader
        title="Upload recording"
        description="Add an audio or video recording of a meeting. It's transcribed automatically after upload."
      />
      <UploadRecordingForm />
    </div>
  );
}
