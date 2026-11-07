"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { FormAlert } from "@/components/auth/form-alert";
import { PasswordInput } from "@/components/auth/password-input";
import { FormField } from "@/components/shared/form-field";
import { Button } from "@/components/ui/button";
import { useChangePassword } from "@/hooks/use-user";
import { applyServerErrors, errorMessage } from "@/lib/errors";
import { passwordChangeSchema, type PasswordChangeValues } from "@/lib/validations/user";
import { ApiError } from "@/services/api-client";

const EMPTY: PasswordChangeValues = { current_password: "", new_password: "", confirm_password: "" };

export function PasswordForm() {
  const changePassword = useChangePassword();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors },
  } = useForm<PasswordChangeValues>({ resolver: zodResolver(passwordChangeSchema), defaultValues: EMPTY });

  const onSubmit = handleSubmit(({ current_password, new_password }) => {
    setFormError(null);
    changePassword.mutate(
      { current_password, new_password },
      {
        onSuccess: () => {
          reset(EMPTY);
          toast.success("Password changed. Other devices have been signed out.");
        },
        onError: (error) => {
          if (error instanceof ApiError && error.code === "INVALID_CURRENT_PASSWORD") {
            setError("current_password", { message: "Current password is incorrect" });
          } else if (error instanceof ApiError && error.code === "PASSWORD_UNCHANGED") {
            setError("new_password", { message: "Choose a password different from the current one" });
          } else if (!applyServerErrors(error, setError, ["current_password", "new_password"])) {
            setFormError(errorMessage(error));
          }
        },
      },
    );
  });

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label="Change password">
      <FormAlert message={formError} />
      <FormField label="Current password" error={errors.current_password?.message}>
        {(c) => <PasswordInput {...c} autoComplete="current-password" {...register("current_password")} />}
      </FormField>
      <div className="grid gap-4 sm:grid-cols-2">
        <FormField label="New password" error={errors.new_password?.message}>
          {(c) => <PasswordInput {...c} autoComplete="new-password" {...register("new_password")} />}
        </FormField>
        <FormField label="Confirm new password" error={errors.confirm_password?.message}>
          {(c) => <PasswordInput {...c} autoComplete="new-password" {...register("confirm_password")} />}
        </FormField>
      </div>
      <div className="flex justify-end">
        <Button type="submit" disabled={changePassword.isPending}>
          {changePassword.isPending && <Loader2 className="animate-spin" aria-hidden />}
          Change password
        </Button>
      </div>
    </form>
  );
}
