"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { FormField } from "@/components/shared/form-field";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useUpdateProfile } from "@/hooks/use-user";
import { applyServerErrors, errorMessage } from "@/lib/errors";
import { profileSchema, type ProfileValues } from "@/lib/validations/user";
import type { User } from "@/types/user";

export function ProfileForm({ user }: { user: User }) {
  const updateProfile = useUpdateProfile();
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors, isDirty },
  } = useForm<ProfileValues>({ resolver: zodResolver(profileSchema), values: { full_name: user.full_name } });

  const onSubmit = handleSubmit((values) =>
    updateProfile.mutate(values, {
      onSuccess: (updated) => {
        reset({ full_name: updated.full_name });
        toast.success("Profile updated");
      },
      onError: (error) => {
        if (!applyServerErrors(error, setError, ["full_name"])) toast.error(errorMessage(error));
      },
    }),
  );

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label="Profile">
      <FormField label="Full name" error={errors.full_name?.message}>
        {(c) => <Input {...c} autoComplete="name" {...register("full_name")} />}
      </FormField>
      <FormField label="Email" description="Email changes aren't supported yet.">
        {(c) => <Input {...c} type="email" value={user.email} readOnly disabled />}
      </FormField>
      <div className="flex justify-end">
        <Button type="submit" disabled={!isDirty || updateProfile.isPending}>
          {updateProfile.isPending && <Loader2 className="animate-spin" aria-hidden />}
          Save changes
        </Button>
      </div>
    </form>
  );
}
