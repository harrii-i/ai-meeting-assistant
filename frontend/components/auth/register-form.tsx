"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { FormAlert } from "@/components/auth/form-alert";
import { PasswordInput } from "@/components/auth/password-input";
import { FormField } from "@/components/shared/form-field";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/hooks/use-auth";
import { ROUTES } from "@/lib/constants";
import { applyServerErrors, errorMessage } from "@/lib/errors";
import { PASSWORD_MIN, registerSchema, type RegisterValues } from "@/lib/validations/auth";

export function RegisterForm() {
  const { register: registerAccount } = useAuth();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<RegisterValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { full_name: "", email: "", password: "", confirm_password: "" },
  });

  const onSubmit = handleSubmit(({ full_name, email, password }) => {
    setFormError(null);
    // The backend starts a session on registration; the GuestGuard then redirects to the dashboard.
    registerAccount.mutate(
      { full_name, email, password },
      {
        onError: (error) => {
          if (!applyServerErrors(error, setError, ["full_name", "email", "password"])) {
            setFormError(errorMessage(error));
          }
        },
      },
    );
  });

  const busy = registerAccount.isPending || registerAccount.isSuccess;
  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label="Create account">
      <FormAlert message={formError} />
      <FormField label="Full name" error={errors.full_name?.message}>
        {(control) => <Input {...control} autoComplete="name" placeholder="Ada Lovelace" {...register("full_name")} />}
      </FormField>
      <FormField label="Email" error={errors.email?.message}>
        {(control) => (
          <Input {...control} type="email" autoComplete="email" placeholder="you@company.com" {...register("email")} />
        )}
      </FormField>
      <FormField
        label="Password"
        error={errors.password?.message}
        description={`At least ${PASSWORD_MIN} characters, including a letter and a number.`}
      >
        {(control) => <PasswordInput {...control} autoComplete="new-password" {...register("password")} />}
      </FormField>
      <FormField label="Confirm password" error={errors.confirm_password?.message}>
        {(control) => <PasswordInput {...control} autoComplete="new-password" {...register("confirm_password")} />}
      </FormField>
      <Button type="submit" className="w-full" size="lg" disabled={busy}>
        {busy && <Loader2 className="animate-spin" aria-hidden />}
        {busy ? "Creating account…" : "Create account"}
      </Button>
      <p className="text-center text-sm text-muted-foreground">
        Already have an account?{" "}
        <Link href={ROUTES.login} className="font-medium text-foreground underline-offset-4 hover:underline">
          Sign in
        </Link>
      </p>
    </form>
  );
}
