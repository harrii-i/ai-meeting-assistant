"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { ConnectionError } from "@/components/auth/connection-error";
import { FullPageLoader } from "@/components/shared/states";
import { safeNextPath } from "@/lib/redirect";
import { useAuthBootstrap } from "@/providers/auth-provider";
import { useAuthStore } from "@/stores/auth-store";

/** Wraps /login and /register: signed-in users are sent on to `next` (or the dashboard). */
export function GuestGuard({ children }: { children: ReactNode }) {
  const status = useAuthStore((s) => s.status);
  const { bootError } = useAuthBootstrap();
  const router = useRouter();
  const next = safeNextPath(useSearchParams().get("next"));

  useEffect(() => {
    if (status === "authenticated") router.replace(next);
  }, [status, next, router]);

  if (status === "unauthenticated") return <>{children}</>;
  if (bootError) return <ConnectionError />;
  return <FullPageLoader className="min-h-64" />;
}
