import type { User } from "@/types/user";

/** Mirrors backend `AuthSession` (the `data` of register/login/refresh/password-change). */
export interface AuthSession {
  access_token: string;
  token_type: "bearer";
  /** Access-token lifetime in seconds. */
  expires_in: number;
  user: User;
}

export interface LoginInput {
  email: string;
  password: string;
}

export interface RegisterInput {
  email: string;
  password: string;
  full_name: string;
}

export type AuthStatus = "loading" | "authenticated" | "unauthenticated";
