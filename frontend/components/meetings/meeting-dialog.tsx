"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { FormAlert } from "@/components/auth/form-alert";
import { FormField } from "@/components/shared/form-field";
import { OptionSelect } from "@/components/shared/option-select";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useCreateMeeting, useUpdateMeeting } from "@/hooks/use-meetings";
import { LANGUAGE_OPTIONS, ROUTES } from "@/lib/constants";
import { applyServerErrors, errorMessage } from "@/lib/errors";
import { DESCRIPTION_MAX, meetingSchema, type MeetingFormValues } from "@/lib/validations/meeting";
import type { Meeting } from "@/types/meeting";

type Mode = { mode: "create"; meeting?: undefined } | { mode: "edit"; meeting: Meeting };

type Props = Mode & {
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

function defaults(meeting?: Meeting): MeetingFormValues {
  return {
    title: meeting?.title ?? "",
    description: meeting?.description ?? "",
    // The form validates `language` against its options even when the field is hidden (edit mode), and
    // the API accepts any ISO 639 code, so a code the form doesn't offer must not block saving.
    language: LANGUAGE_OPTIONS.find((o) => o.value === meeting?.requested_language)?.value ?? "auto",
  };
}

/** Create a meeting (then open it) or edit its title and description. */
export function MeetingDialog({ open, onOpenChange, ...mode }: Props) {
  const router = useRouter();
  const createMeeting = useCreateMeeting();
  const updateMeeting = useUpdateMeeting();
  const pending = createMeeting.isPending || updateMeeting.isPending;

  async function save(values: MeetingFormValues) {
    const description = values.description || null;
    if (mode.mode === "create") {
      const created = await createMeeting.mutateAsync({ title: values.title, description, language: values.language });
      toast.success("Meeting created");
      onOpenChange(false);
      router.push(ROUTES.meeting(created.id));
    } else {
      await updateMeeting.mutateAsync({ id: mode.meeting.id, input: { title: values.title, description } });
      toast.success("Meeting updated");
      onOpenChange(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => !pending && onOpenChange(next)}>
      <DialogContent className="sm:max-w-lg">
        {/* The popup unmounts when closed, so every open starts with a fresh form. */}
        <MeetingForm {...mode} pending={pending} onSave={save} onCancel={() => onOpenChange(false)} />
      </DialogContent>
    </Dialog>
  );
}

function MeetingForm({
  mode,
  meeting,
  pending,
  onSave,
  onCancel,
}: Mode & { pending: boolean; onSave: (values: MeetingFormValues) => Promise<void>; onCancel: () => void }) {
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    control,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<MeetingFormValues>({ resolver: zodResolver(meetingSchema), defaultValues: defaults(meeting) });
  const descriptionLength = useWatch({ control, name: "description" })?.length ?? 0;

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    try {
      await onSave(values);
    } catch (error) {
      if (!applyServerErrors(error, setError, ["title", "description", "language"])) setFormError(errorMessage(error));
    }
  });

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4">
      <DialogHeader>
        <DialogTitle>{mode === "create" ? "New meeting" : "Edit meeting"}</DialogTitle>
        <DialogDescription>
          {mode === "create"
            ? "Create a workspace for a meeting. You can upload its recording from the meeting page."
            : "Update the meeting's title and description."}
        </DialogDescription>
      </DialogHeader>
      <FormAlert message={formError} />
      <FormField label="Title" error={errors.title?.message}>
        {(c) => <Input {...c} placeholder="Product planning meeting" autoFocus {...register("title")} />}
      </FormField>
      <FormField
        label="Description"
        error={errors.description?.message}
        description={`${descriptionLength}/${DESCRIPTION_MAX} · optional`}
      >
        {(c) => (
          <Textarea
            {...c}
            rows={4}
            className="max-h-60"
            placeholder="What is this meeting about?"
            {...register("description")}
          />
        )}
      </FormField>
      {mode === "create" && (
        <FormField
          label="Spoken language"
          error={errors.language?.message}
          description="Used for transcription. Automatic detection works well for most recordings."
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
      )}
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onCancel} disabled={pending}>
          Cancel
        </Button>
        <Button type="submit" disabled={pending}>
          {pending && <Loader2 className="animate-spin" aria-hidden />}
          {mode === "create" ? "Create meeting" : "Save changes"}
        </Button>
      </DialogFooter>
    </form>
  );
}
