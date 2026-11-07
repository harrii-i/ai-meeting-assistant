"use client";

import { useQueryClient } from "@tanstack/react-query";
import { createContext, use, useCallback, useEffect, useState, type ReactNode } from "react";

import { queryKeys } from "@/lib/query-keys";
import { refreshSession } from "@/services/api-client";
import { useAuthStore } from "@/stores/auth-store";
import type { User } from "@/types/user";

interface AuthBootstrap {
  /** Set when the session couldn't be restored because the API was unreachable. */
  bootError: Error | null;
  retryBootstrap: () => void;
}

const AuthBootstrapContext = createContext<AuthBootstrap | null>(null);

/**
 * Restores the session once on page load by exchanging the HttpOnly refresh
 * cookie for an access token (`POST /auth/refresh`), and wipes all cached server
 * data whenever the session ends so nothing leaks between accounts.
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [bootError, setBootError] = useState<Error | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (useAuthStore.getState().status !== "loading") return;
    let cancelled = false;
    refreshSession()
      .then((session) => {
        if (cancelled) return;
        if (session) queryClient.setQueryData<User>(queryKeys.user.me, session.user);
        else useAuthStore.getState().clearSession();
      })
      .catch((error: Error) => {
        if (!cancelled) setBootError(error);
      });
    return () => {
      cancelled = true;
    };
  }, [queryClient, attempt]);

  useEffect(
    () =>
      useAuthStore.subscribe((state, prev) => {
        if (prev.status === "authenticated" && state.status === "unauthenticated") queryClient.clear();
      }),
    [queryClient],
  );

  const retryBootstrap = useCallback(() => {
    setBootError(null);
    setAttempt((n) => n + 1);
  }, []);

  return <AuthBootstrapContext value={{ bootError, retryBootstrap }}>{children}</AuthBootstrapContext>;
}

export function useAuthBootstrap(): AuthBootstrap {
  const ctx = use(AuthBootstrapContext);
  if (!ctx) throw new Error("useAuthBootstrap must be used within <AuthProvider>");
  return ctx;
}
