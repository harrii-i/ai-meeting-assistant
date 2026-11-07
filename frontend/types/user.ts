/** Mirrors backend `UserRead`. */
export interface User {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

/** Mirrors backend `UserUpdate` (only editable profile fields). */
export interface UserUpdateInput {
  full_name?: string;
}

export interface PasswordChangeInput {
  current_password: string;
  new_password: string;
}
