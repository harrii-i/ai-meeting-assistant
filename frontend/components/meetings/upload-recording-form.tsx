"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, Upload } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { FormAlert } from "@/components/auth/form-alert";
import { RecordingPicker } from "@/components/meetings/recording-picker";
import { UploadProgress } from "@/components/meetings/upload-progress";
import { FormField } from "@/components/shared/form-field";
import { OptionSelect } from "@/components/shared/option-select";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useCreateMeeting, useUpdateMeeting } from "@/hooks/use-meetings";
import { useRecordingUpload } from "@/hooks/use-recording-upload";
import { EXPECTED_SPEAKER_OPTIONS, LANGUAGE_OPTIONS, ROUTES } from "@/lib/constants";
import { applyServerErrors, errorMessage, isAbortError } from "@/lib/errors";
import { meetingSchema, TITLE_MAX } from "@/lib/validations/meeting";
import { titleFromFileName, validateRecordingFile } from "@/lib/validations/recording";
import { ApiError } from "@/services/api-client";

const uploadSchema = meetingSchema.extend({
  expected_speakers: z.enum(EXPECTED_SPEAKER_OPTIONS.map((o) => o.value) as [string, ...string[]]),
});
type UploadFormValues = z.infer<typeof uploadSchema>;

/** Errors about the file itself are shown on the file field, not as a form error. */
const FILE_ERROR_CODES = new Set(["RECORDING_TOO_LARGE", "UNSUPPORTED_RECORDING_FORMAT"]);

/** Create a meeting from a recording: details first, then the upload, then the meeting page. */
export function UploadRecordingForm() {
  const router = useRouter();
  const createMeeting = useCreateMeeting();
  const updateMeeting = useUpdateMeeting();
  const upload = useRecordingUpload();
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  // Set once the meeting exists, so a retry after a failed upload doesn't create a second one.
  const [meetingId, setMeetingId] = useState<string | null>(null);

  const {
    register,
    control,
    handleSubmit,
    getValues,
    setValue,
    setError,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<UploadFormValues>({
    resolver: zodResolver(uploadSchema),
    defaultValues: { title: "", description: "", language: "auto", expected_speakers: "auto" },
  });

  function selectFile(next: File) {
    const problem = validateRecordingFile(next);
    setFileError(problem);
    setFile(problem ? null : next);
    if (!problem && !getValues("title").trim()) {
      setValue("title", titleFromFileName(next.name).slice(0, TITLE_MAX), { shouldValidate: true });
    }
  }

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    if (!file) {
      setFileError("Choose a recording to upload.");
      return;
    }
    const details = {
      title: values.title,
      description: values.description || null,
      language: values.language,
      expected_speakers: values.expected_speakers === "auto" ? null : Number(values.expected_speakers),
    };

    let id = meetingId;
    try {
      if (id) {
        await updateMeeting.mutateAsync({ id, input: details });
      } else {
        id = (await createMeeting.mutateAsync(details)).id;
        setMeetingId(id);
      }
    } catch (error) {
      if (!applyServerErrors(error, setError, ["title", "description", "language"])) setFormError(errorMessage(error));
      return;
    }

    try {
      await upload.start(id, file);
    } catch (error) {
      if (isAbortError(error)) {
        toast("Upload cancelled");
      } else if (error instanceof ApiError && FILE_ERROR_CODES.has(error.code)) {
        setFile(null);
        setFileError(errorMessage(error));
      } else {
        setFormError(`The meeting was saved, but the recording didn't upload. ${errorMessage(error)}`);
      }
      return;
    }
    toast.success("Recording uploaded. Processing has been queued.");
    // Next keeps visited pages mounted (hidden) for back/forward, so start over for the next visit.
    reset();
    setFile(null);
    setMeetingId(null);
    router.push(ROUTES.meeting(id));
  });

  const busy = isSubmitting;

  return (
    <Card>
      <CardContent>
        <form onSubmit={onSubmit} noValidate className="space-y-5">
          <FormAlert message={formError} />
          <FormField label="Recording" error={fileError ?? undefined}>
            {(c) => (
              <RecordingPicker
                {...c}
                file={file}
                onSelect={selectFile}
                onClear={() => setFile(null)}
                disabled={busy}
              />
            )}
          </FormField>
          <FormField label="Title" error={errors.title?.message}>
            {(c) => <Input {...c} placeholder="Product planning meeting" disabled={busy} {...register("title")} />}
          </FormField>
          <FormField label="Description" error={errors.description?.message} description="Optional">
            {(c) => (
              <Textarea
                {...c}
                rows={3}
                className="max-h-48"
                placeholder="What is this meeting about?"
                disabled={busy}
                {...register("description")}
              />
            )}
          </FormField>
          <div className="grid gap-5 sm:grid-cols-2">
            <FormField
              label="Spoken language"
              error={errors.language?.message}
              description="Automatic detection works well for most recordings."
            >
              {(c) => (
                <Controller
                  control={control}
                  name="language"
                  render={({ field }) => (
                    <OptionSelect {...c} options={LANGUAGE_OPTIONS} value={field.value} onChange={field.onChange} />
                  )}
                />
              )}
            </FormField>
            <FormField label="Number of speakers" description="Helps tell speakers apart. Optional.">
              {(c) => (
                <Controller
                  control={control}
                  name="expected_speakers"
                  render={({ field }) => (
                    <OptionSelect
                      {...c}
                      options={EXPECTED_SPEAKER_OPTIONS}
                      value={field.value}
                      onChange={field.onChange}
                    />
                  )}
                />
              )}
            </FormField>
          </div>
          {upload.progress !== null && <UploadProgress fraction={upload.progress} onCancel={upload.cancel} />}
          <div className="flex justify-end">
            <Button type="submit" disabled={busy}>
              {busy ? <Loader2 className="animate-spin" aria-hidden /> : <Upload aria-hidden />}
              Upload and transcribe
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
