import { describe, expect, it } from "vitest";

import { toApiParams } from "@/hooks/use-meeting-list-params";
import { IN_PROGRESS_STATUSES, MEETINGS_PAGE_SIZE } from "@/lib/constants";
import { formatDuration, formatFileSize, initials } from "@/lib/format";
import { safeNextPath } from "@/lib/redirect";
import { loginSchema, registerSchema } from "@/lib/validations/auth";
import { meetingSchema } from "@/lib/validations/meeting";
import { passwordChangeSchema } from "@/lib/validations/user";

/** First message per field — what the form resolver displays. */
const messages = (result: { success: boolean; error?: { issues: { path: PropertyKey[]; message: string }[] } }) => {
  const out: Record<string, string> = {};
  for (const issue of result.error?.issues ?? []) out[issue.path.join(".")] ??= issue.message;
  return out;
};

describe("auth validation (mirrors backend rules)", () => {
  const valid = { full_name: "Ada", email: "ada@example.com", password: "Analytical1", confirm_password: "Analytical1" };

  it("accepts a valid registration and trims email/name", () => {
    const parsed = registerSchema.parse({ ...valid, email: "  ada@example.com ", full_name: "  Ada " });
    expect(parsed.email).toBe("ada@example.com");
    expect(parsed.full_name).toBe("Ada");
  });

  it.each([
    ["short1", "Use at least 8 characters"],
    ["lettersonly", "Include at least one letter and one number"],
    ["12345678", "Include at least one letter and one number"],
    [" Padded123", "Password must not start or end with a space"],
    ["a1".repeat(65), "Use at most 128 characters"],
  ])("rejects weak password %j", (password, message) => {
    expect(messages(registerSchema.safeParse({ ...valid, password, confirm_password: password })).password).toBe(message);
  });

  it("requires matching confirmation, a name and a valid email", () => {
    const result = messages(registerSchema.safeParse({ full_name: " ", email: "nope", password: "Analytical1", confirm_password: "x" }));
    expect(result).toMatchObject({
      full_name: "Full name is required",
      email: "Enter a valid email address",
      confirm_password: "Passwords do not match",
    });
  });

  it("login only requires presence", () => {
    expect(loginSchema.safeParse({ email: "a@b.co", password: "x" }).success).toBe(true);
    expect(messages(loginSchema.safeParse({ email: "", password: "" }))).toEqual({
      email: "Email is required",
      password: "Password is required",
    });
  });

  it("password change must differ from the current password", () => {
    const same = passwordChangeSchema.safeParse({
      current_password: "Analytical1",
      new_password: "Analytical1",
      confirm_password: "Analytical1",
    });
    expect(messages(same).new_password).toMatch(/different/);
  });
});

describe("meeting validation", () => {
  it("enforces title and description limits and known languages", () => {
    expect(meetingSchema.safeParse({ title: "Sync", description: "", language: "auto" }).success).toBe(true);
    const bad = messages(meetingSchema.safeParse({ title: "  ", description: "x".repeat(5001), language: "klingon" }));
    expect(Object.keys(bad).sort()).toEqual(["description", "language", "title"]);
  });
});

describe("meeting list URL state → API params", () => {
  it("maps defaults", () => {
    expect(toApiParams({ search: "", status: "all", sort: "newest", page: 1 })).toEqual({
      page: 1,
      page_size: MEETINGS_PAGE_SIZE,
      search: undefined,
      status: undefined,
      sort_by: "created_at",
      sort_order: "desc",
    });
  });

  it("maps grouped status filters and sort options onto backend values", () => {
    const params = toApiParams({ search: " q ", status: "in_progress", sort: "title_asc", page: 3 });
    expect(params).toMatchObject({ page: 3, search: "q", sort_by: "title", sort_order: "asc" });
    expect(params.status).toEqual(IN_PROGRESS_STATUSES);
    expect(toApiParams({ search: "", status: "completed", sort: "oldest", page: 1 })).toMatchObject({
      status: ["completed"],
      sort_by: "created_at",
      sort_order: "asc",
    });
  });
});

describe("helpers", () => {
  it.each([
    [null, "/dashboard"],
    ["/meetings?status=failed", "/meetings?status=failed"],
    ["//evil.com", "/dashboard"],
    ["https://evil.com", "/dashboard"],
    ["/\\evil.com", "/dashboard"],
    ["/login", "/dashboard"],
  ])("safeNextPath(%j) → %j", (input, expected) => {
    expect(safeNextPath(input)).toBe(expected);
  });

  it("formats durations, sizes and initials", () => {
    expect(formatDuration(null)).toBeNull();
    expect(formatDuration(42)).toBe("42s");
    expect(formatDuration(125)).toBe("2m 5s");
    expect(formatDuration(3725)).toBe("1h 2m");
    expect(formatFileSize(512)).toBe("512 B");
    expect(formatFileSize(5 * 1024 * 1024)).toBe("5.0 MB");
    expect(initials("Ada Lovelace")).toBe("AL");
    expect(initials("Cher")).toBe("CH");
  });
});
