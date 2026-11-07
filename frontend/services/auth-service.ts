import { apiData, refreshSession } from "@/services/api-client";
import type { AuthSession, LoginInput, RegisterInput } from "@/types/auth";
import type { User } from "@/types/user";

/** POST /auth/register — creates the account and starts a session (sets the refresh cookie). */
export function register(input: RegisterInput): Promise<AuthSession> {
  return apiData<AuthSession>("/auth/register", { method: "POST", json: input, auth: false });
}

/** POST /auth/login */
export function login(input: LoginInput): Promise<AuthSession> {
  return apiData<AuthSession>("/auth/login", { method: "POST", json: input, auth: false });
}

/** POST /auth/logout — revokes the refresh token from the cookie and clears it. Idempotent. */
export async function logout(): Promise<void> {
  await apiData<null>("/auth/logout", { method: "POST", auth: false });
}

/** POST /auth/refresh — rotates the refresh cookie; null when there is no valid session. */
export const refreshToken = refreshSession;

/** GET /auth/me */
export function getCurrentUser(signal?: AbortSignal): Promise<User> {
  return apiData<User>("/auth/me", { signal });
}
