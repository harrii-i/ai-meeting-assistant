import { z } from "zod";

import { LANGUAGE_OPTIONS } from "@/lib/constants";

/** Mirrors backend `MeetingCreate` / `MeetingUpdate` limits. */
export const TITLE_MAX = 255;
export const DESCRIPTION_MAX = 5000;

const languageValues = LANGUAGE_OPTIONS.map((o) => o.value) as [string, ...string[]];

export const meetingSchema = z.object({
  title: z.string().trim().min(1, "Title is required").max(TITLE_MAX, `Use at most ${TITLE_MAX} characters`),
  description: z.string().trim().max(DESCRIPTION_MAX, `Use at most ${DESCRIPTION_MAX} characters`),
  language: z.enum(languageValues),
});

export type MeetingFormValues = z.infer<typeof meetingSchema>;
