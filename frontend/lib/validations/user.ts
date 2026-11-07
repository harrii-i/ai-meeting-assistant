import { z } from "zod";

import { fullNameSchema, newPasswordSchema, PASSWORD_MAX } from "@/lib/validations/auth";

export const profileSchema = z.object({ full_name: fullNameSchema });

export const passwordChangeSchema = z
  .object({
    current_password: z.string().min(1, "Enter your current password").max(PASSWORD_MAX),
    new_password: newPasswordSchema,
    confirm_password: z.string().min(1, "Confirm your new password"),
  })
  .refine((v) => v.new_password === v.confirm_password, {
    path: ["confirm_password"],
    message: "Passwords do not match",
  })
  .refine((v) => v.new_password !== v.current_password, {
    path: ["new_password"],
    message: "Choose a password different from the current one",
  });

export type ProfileValues = z.infer<typeof profileSchema>;
export type PasswordChangeValues = z.infer<typeof passwordChangeSchema>;
