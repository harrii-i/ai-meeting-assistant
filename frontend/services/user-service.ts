import { apiData } from "@/services/api-client";
import type { AuthSession } from "@/types/auth";
import type { PasswordChangeInput, User, UserUpdateInput } from "@/types/user";

/** GET /users/me */
export function getProfile(signal?: AbortSignal): Promise<User> {
  return apiData<User>("/users/me", { signal });
}

/** PATCH /users/me — only editable profile fields. */
export function updateProfile(input: UserUpdateInput): Promise<User> {
  return apiData<User>("/users/me", { method: "PATCH", json: input });
}

/** POST /users/me/password — revokes every session and returns a fresh one for this browser. */
export function changePassword(input: PasswordChangeInput): Promise<AuthSession> {
  return apiData<AuthSession>("/users/me/password", { method: "POST", json: input });
}
