"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { toast } from "sonner";

import { ConnectionError } from "@/components/auth/connection-error";
import { FullPageLoader } from "@/components/shared/states";
import { ROUTES } from "@/lib/constants";
import { useAuthBootstrap } from "@/providers/auth-provider";
import { useAuthStore } from "@/stores/auth-store";

/**
 * Client-side gate for the authenticated app. This is a UX convenience, not a
 * security boundary: every API call is still authorized by the backend.
 *
 * Renders nothing protected until the session is known, and redirects to
 * /login?next=<current path> once it is known to be absent.
 */
export function AuthGuard({ children }: { children: ReactNode }) {
  const status = useAuthStore((s) => s.status);
  const sessionExpired = useAuthStore((s) => s.sessionExpired);
  const { bootError } = useAuthBootstrap();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (status !== "unauthenticated") return;
    if (sessionExpired) {
      toast.warning("Your session has expired. Please sign in again.", { id: "session-expired" });
      useAuthStore.getState().acknowledgeExpiry();
    }
    const query = typeof window === "undefined" ? "" : window.location.search;
    router.replace(`${ROUTES.login}?next=${encodeURIComponent(pathname + query)}`);
  }, [status, sessionExpired, pathname, router]);

  if (status === "authenticated") return <>{children}</>;
  if (bootError) return <ConnectionError />;
  return <FullPageLoader label={status === "loading" ? "Restoring your session…" : "Redirecting to sign in…"} />;
}
