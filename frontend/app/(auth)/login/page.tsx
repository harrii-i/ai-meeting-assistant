import type { Metadata } from "next";
import { Suspense } from "react";

import { GuestGuard } from "@/components/auth/guest-guard";
import { LoginForm } from "@/components/auth/login-form";
import { FullPageLoader } from "@/components/shared/states";

export const metadata: Metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">Welcome back</h1>
        <p className="text-sm text-muted-foreground">Sign in to your meeting workspace.</p>
      </div>
      {/* GuestGuard reads ?next=, which is request data — it must sit behind Suspense. */}
      <Suspense fallback={<FullPageLoader className="min-h-64" />}>
        <GuestGuard>
          <LoginForm />
        </GuestGuard>
      </Suspense>
    </div>
  );
}
