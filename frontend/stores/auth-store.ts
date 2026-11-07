import { create } from "zustand";

import type { AuthStatus } from "@/types/auth";

/**
 * Client-side session state.
 *
 * Holds only what the browser must keep between requests: the short-lived
 * access token (in memory — never localStorage) and the session status. The
 * refresh token lives in an HttpOnly cookie set by the API and is invisible to
 * JavaScript. The user profile is server data and lives in TanStack Query
 * (`queryKeys.user.me`), not here.
 */
interface AuthState {
  status: AuthStatus;
  accessToken: string | null;
  /** True when an established session ended involuntarily (refresh failed). */
  sessionExpired: boolean;
  setAccessToken: (token: string) => void;
  /** End the session. `expired` distinguishes "your session expired" from a normal logout. */
  clearSession: (options?: { expired?: boolean }) => void;
  acknowledgeExpiry: () => void;
}

export const useAuthStore = create<AuthState>()((set) => ({
  status: "loading",
  accessToken: null,
  sessionExpired: false,
  setAccessToken: (token) => set({ accessToken: token, status: "authenticated", sessionExpired: false }),
  clearSession: (options) =>
    set({ accessToken: null, status: "unauthenticated", sessionExpired: options?.expired ?? false }),
  acknowledgeExpiry: () => set({ sessionExpired: false }),
}));
