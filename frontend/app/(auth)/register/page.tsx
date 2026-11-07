import type { Metadata } from "next";
import { Suspense } from "react";

import { GuestGuard } from "@/components/auth/guest-guard";
import { RegisterForm } from "@/components/auth/register-form";
import { FullPageLoader } from "@/components/shared/states";

export const metadata: Metadata = { title: "Create account" };

export default function RegisterPage() {
  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">Create your account</h1>
        <p className="text-sm text-muted-foreground">Start turning recordings into meeting notes.</p>
      </div>
      <Suspense fallback={<FullPageLoader className="min-h-64" />}>
        <GuestGuard>
          <RegisterForm />
        </GuestGuard>
      </Suspense>
    </div>
  );
}
