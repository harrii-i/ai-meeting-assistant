import { describe, expect, it, vi } from "vitest";

import { ApiError, apiData, buildQuery, refreshSession } from "@/services/api-client";
import * as authService from "@/services/auth-service";
import * as meetingService from "@/services/meeting-service";
import { useAuthStore } from "@/stores/auth-store";

import { fail, mockApi, ok, signIn, testUser } from "../utils";

const session = (token: string) => ok({ access_token: token, token_type: "bearer", expires_in: 900, user: testUser });

describe("api client", () => {
  it("unwraps the envelope and sends the access token with credentials", async () => {
    signIn("tok-1");
    const calls = mockApi(() => ({ body: ok(testUser) }));
    await expect(apiData("/users/me")).resolves.toEqual(testUser);
    expect(calls[0].url.href).toBe("http://api.test/api/v1/users/me");
    expect(calls[0].headers.Authorization).toBe("Bearer tok-1");
    const init = vi.mocked(fetch).mock.calls[0][1]!;
    expect(init.credentials).toBe("include");
  });

  it("builds query strings with repeated keys and drops empty values", () => {
    expect(buildQuery({ page: 2, search: "", status: ["queued", "processing"], sort_by: undefined })).toBe(
      "?page=2&status=queued&status=processing",
    );
    expect(buildQuery({})).toBe("");
  });

  it("passes list parameters through to the backend contract", async () => {
    signIn();
    const calls = mockApi(() => ({ body: ok({ items: [], total: 0, page: 1, page_size: 12, pages: 0 }) }));
    await meetingService.getMeetings({
      page: 3,
      page_size: 12,
      search: "  plan ",
      status: ["completed"],
      sort_by: "created_at",
      sort_order: "asc",
    });
    expect(Object.fromEntries(calls[0].url.searchParams)).toEqual({
      page: "3",
      page_size: "12",
      search: "plan",
      status: "completed",
      sort_by: "created_at",
      sort_order: "asc",
    });
  });

  it("turns error envelopes into ApiError with the backend code", async () => {
    signIn();
    mockApi(() => ({
      status: 422,
      body: fail("VALIDATION_ERROR", "Request validation failed", [
        { loc: ["body", "title"], message: "String should have at least 1 character", type: "string_too_short" },
      ]),
    }));
    const error = await meetingService.createMeeting({ title: "" }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 422, code: "VALIDATION_ERROR", requestId: "req-1" });
    expect((error as ApiError).validationIssues[0].loc).toEqual(["body", "title"]);
  });

  it("reports network failures and non-JSON errors", async () => {
    signIn();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(apiData("/meetings")).rejects.toMatchObject({ code: "NETWORK_ERROR", status: 0 });

    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>Bad gateway</html>", { status: 502 })));
    await expect(apiData("/meetings")).rejects.toMatchObject({ code: "HTTP_ERROR", status: 502 });
  });

  it("times out slow requests", async () => {
    signIn();
    vi.stubGlobal(
      "fetch",
      vi.fn(
        (_: unknown, init: RequestInit) =>
          new Promise((_resolve, reject) => init.signal!.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")))),
      ),
    );
    await expect(apiData("/meetings", { timeoutMs: 20 })).rejects.toMatchObject({ code: "TIMEOUT" });
  });

  it("refreshes an expired access token once and retries the request", async () => {
    signIn("expired");
    const calls = mockApi(({ url, headers }) => {
      if (url.pathname.endsWith("/auth/refresh")) return { body: session("fresh") };
      if (headers.Authorization === "Bearer expired") return { status: 401, body: fail("ACCESS_TOKEN_EXPIRED") };
      return { body: ok(testUser) };
    });
    await expect(apiData("/users/me")).resolves.toEqual(testUser);
    expect(calls.map((c) => `${c.method} ${c.url.pathname}`)).toEqual([
      "GET /api/v1/users/me",
      "POST /api/v1/auth/refresh",
      "GET /api/v1/users/me",
    ]);
    expect(calls[2].headers.Authorization).toBe("Bearer fresh");
    expect(useAuthStore.getState().accessToken).toBe("fresh");
  });

  it("shares one refresh between concurrent requests", async () => {
    signIn("expired");
    const calls = mockApi(({ url, headers }) => {
      if (url.pathname.endsWith("/auth/refresh")) return { body: session("fresh") };
      if (headers.Authorization === "Bearer expired") return { status: 401, body: fail("ACCESS_TOKEN_EXPIRED") };
      return { body: ok(null) };
    });
    await Promise.all([apiData("/a"), apiData("/b"), apiData("/c")]);
    expect(calls.filter((c) => c.url.pathname.endsWith("/auth/refresh"))).toHaveLength(1);
  });

  it("ends the session as expired when the refresh fails", async () => {
    signIn("expired");
    mockApi(({ url }) =>
      url.pathname.endsWith("/auth/refresh")
        ? { status: 401, body: fail("REFRESH_TOKEN_EXPIRED") }
        : { status: 401, body: fail("ACCESS_TOKEN_EXPIRED") },
    );
    await expect(apiData("/users/me")).rejects.toMatchObject({ status: 401, code: "ACCESS_TOKEN_EXPIRED" });
    expect(useAuthStore.getState()).toMatchObject({ status: "unauthenticated", accessToken: null, sessionExpired: true });
  });

  it("does not refresh for other 401s or unauthenticated endpoints", async () => {
    signIn();
    const calls = mockApi(() => ({ status: 401, body: fail("INVALID_CREDENTIALS", "Invalid email or password") }));
    await expect(authService.login({ email: "a@b.co", password: "x" })).rejects.toMatchObject({
      code: "INVALID_CREDENTIALS",
    });
    await expect(apiData("/users/me")).rejects.toMatchObject({ code: "INVALID_CREDENTIALS" });
    expect(calls.some((c) => c.url.pathname.endsWith("/auth/refresh"))).toBe(false);
    expect(calls[0].headers.Authorization).toBeUndefined(); // login never sends a token
  });

  it("refreshSession resolves null without a session and rethrows network errors", async () => {
    mockApi(() => ({ status: 401, body: fail("REFRESH_TOKEN_MISSING") }));
    await expect(refreshSession()).resolves.toBeNull();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
    await expect(refreshSession()).rejects.toMatchObject({ code: "NETWORK_ERROR" });
  });

  it("handles 204 responses", async () => {
    signIn();
    mockApi(() => ({ status: 204 }));
    await expect(meetingService.deleteMeeting("abc")).resolves.toBeUndefined();
  });
});
