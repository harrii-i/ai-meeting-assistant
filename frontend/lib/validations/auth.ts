import { z } from "zod";

/** Mirrors the backend password policy (app/schemas/auth.py). */
export const PASSWORD_MIN = 8;
export const PASSWORD_MAX = 128;

export const emailSchema = z
  .string()
  .trim()
  .min(1, "Email is required")
  .email("Enter a valid email address")
  .max(320, "Email is too long");

export const newPasswordSchema = z
  .string()
  .min(PASSWORD_MIN, `Use at least ${PASSWORD_MIN} characters`)
  .max(PASSWORD_MAX, `Use at most ${PASSWORD_MAX} characters`)
  .refine((v) => v.trim() === v, "Password must not start or end with a space")
  .refine((v) => /\p{L}/u.test(v) && /\d/.test(v), "Include at least one letter and one number");

export const fullNameSchema = z.string().trim().min(1, "Full name is required").max(200, "Use at most 200 characters");

export const loginSchema = z.object({
  email: emailSchema,
  password: z.string().min(1, "Password is required").max(PASSWORD_MAX, "Password is too long"),
});

export const registerSchema = z
  .object({
    full_name: fullNameSchema,
    email: emailSchema,
    password: newPasswordSchema,
    confirm_password: z.string().min(1, "Confirm your password"),
  })
  .refine((v) => v.password === v.confirm_password, {
    path: ["confirm_password"],
    message: "Passwords do not match",
  });

export type LoginValues = z.infer<typeof loginSchema>;
export type RegisterValues = z.infer<typeof registerSchema>;
