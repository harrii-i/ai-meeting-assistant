"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { queryKeys } from "@/lib/query-keys";
import * as userService from "@/services/user-service";
import { useAuthStore } from "@/stores/auth-store";
import type { PasswordChangeInput, User, UserUpdateInput } from "@/types/user";

/** The signed-in user's profile. Seeded from the login/refresh response, refetched when stale. */
export function useCurrentUser() {
  const authenticated = useAuthStore((s) => s.status === "authenticated");
  return useQuery({
    queryKey: queryKeys.user.me,
    queryFn: ({ signal }) => userService.getProfile(signal),
    enabled: authenticated,
    staleTime: 5 * 60_000,
  });
}

export function useUpdateProfile() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: UserUpdateInput) => userService.updateProfile(input),
    onSuccess: (user) => queryClient.setQueryData<User>(queryKeys.user.me, user),
  });
}

/** Changing the password revokes every session server-side and returns a new one for this browser. */
export function useChangePassword() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: PasswordChangeInput) => userService.changePassword(input),
    onSuccess: (session) => {
      useAuthStore.getState().setAccessToken(session.access_token);
      queryClient.setQueryData<User>(queryKeys.user.me, session.user);
    },
  });
}
