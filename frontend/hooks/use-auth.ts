"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { queryKeys } from "@/lib/query-keys";
import * as authService from "@/services/auth-service";
import { useAuthStore } from "@/stores/auth-store";
import type { AuthSession, LoginInput, RegisterInput } from "@/types/auth";
import type { User } from "@/types/user";

/** Session status plus login/register/logout actions. Navigation is handled by the route guards. */
export function useAuth() {
  const queryClient = useQueryClient();
  const status = useAuthStore((s) => s.status);

  const startSession = useCallback(
    (session: AuthSession) => {
      queryClient.setQueryData<User>(queryKeys.user.me, session.user);
      useAuthStore.getState().setAccessToken(session.access_token);
    },
    [queryClient],
  );

  const login = useMutation({
    mutationFn: (input: LoginInput) => authService.login(input),
    onSuccess: startSession,
  });

  const register = useMutation({
    mutationFn: (input: RegisterInput) => authService.register(input),
    onSuccess: startSession,
  });

  const logout = useMutation({
    mutationFn: async () => {
      try {
        await authService.logout();
      } catch {
        // Even if the server can't be reached, forget the session locally.
      }
    },
    onSettled: () => {
      useAuthStore.getState().clearSession();
      queryClient.clear();
    },
  });

  return { status, login, register, logout };
}
