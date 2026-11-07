"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { ConnectionError } from "@/components/auth/connection-error";
import { FullPageLoader } from "@/components/shared/states";
import { ROUTES } from "@/lib/constants";
import { useAuthBootstrap } from "@/providers/auth-provider";
import { useAuthStore } from "@/stores/auth-store";

/** `/` sends signed-in users to the dashboard and everyone else to sign in. */
export function RootRedirect() {
  const status = useAuthStore((s) => s.status);
  const { bootError } = useAuthBootstrap();
  const router = useRouter();

  useEffect(() => {
    if (status === "authenticated") router.replace(ROUTES.dashboard);
    if (status === "unauthenticated") router.replace(ROUTES.login);
  }, [status, router]);

  if (bootError) return <ConnectionError />;
  return <FullPageLoader />;
}
