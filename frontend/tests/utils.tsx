import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement, ReactNode } from "react";
import { vi } from "vitest";

import { TooltipProvider } from "@/components/ui/tooltip";
import { AuthProvider } from "@/providers/auth-provider";
import { useAuthStore } from "@/stores/auth-store";
import type { User } from "@/types/user";

export const API = "http://api.test/api/v1";

export const testUser: User = {
  id: "11111111-1111-1111-1111-111111111111",
  email: "ada@example.com",
  full_name: "Ada Lovelace",
  is_active: true,
  created_at: "2026-11-01T10:00:00Z",
  updated_at: "2026-11-01T10:00:00Z",
};

export function meeting(overrides: Record<string, unknown> = {}) {
  return {
    id: "22222222-2222-2222-2222-222222222222",
    title: "Weekly sync",
    description: "Team updates",
    original_filename: null,
    file_size: null,
    duration: null,
    language: null,
    requested_language: null,
    expected_speakers: null,
    status: "pending",
    processing_error: null,
    has_recording: false,
    created_at: "2026-11-05T09:00:00Z",
    updated_at: "2026-11-05T09:00:00Z",
    completed_at: null,
    speaker_count: 0,
    action_item_count: 0,
    summary_preview: null,
    ...overrides,
  };
}

export function page<T>(items: T[], extra: Partial<{ total: number; page: number; page_size: number; pages: number }> = {}) {
  return { items, total: items.length, page: 1, page_size: 20, pages: items.length ? 1 : 0, ...extra };
}

export const ok = <T,>(data: T, message: string | null = null) => ({ success: true, data, message });
export const fail = (code: string, message = code, details: unknown = null) => ({
  success: false,
  error: { code, message, details, request_id: "req-1" },
});

type Reply = { status?: number; body?: unknown } | Response | Promise<never>;
export interface Call {
  method: string;
  signal?: AbortSignal | null;
  url: URL;
  body: unknown;
  headers: Record<string, string>;
}

/**
 * Replace global fetch with a router: `handler(call)` returns `{status, body}`.
 * Returns the list of calls for assertions.
 */
export function mockApi(handler: (call: Call) => Reply | undefined) {
  const calls: Call[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const call: Call = {
      method: init.method ?? "GET",
      url: new URL(String(input)),
      body: init.body ? JSON.parse(String(init.body)) : undefined,
      headers: (init.headers ?? {}) as Record<string, string>,
      signal: init.signal,
    };
    calls.push(call);
    const reply = handler(call);
    if (reply instanceof Promise || reply instanceof Response) return reply;
    if (!reply) throw new Error(`Unhandled request: ${call.method} ${call.url.pathname}${call.url.search}`);
    const status = reply.status ?? 200;
    return new Response(reply.body === undefined || status === 204 ? null : JSON.stringify(reply.body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return calls;
}

/**
 * A `text/event-stream` response that sends `events` and then stays open (like a live stream)
 * unless `end` is set. Close an open one by aborting the request.
 */
export function sse(events: { event: string; data: unknown }[], { end = false, signal }: { end?: boolean; signal?: AbortSignal | null } = {}) {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const { event, data } of events) controller.enqueue(encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
      if (end) controller.close();
      else signal?.addEventListener("abort", () => controller.error(new DOMException("Aborted", "AbortError")));
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

export function createTestQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity }, mutations: { retry: false } } });
}

export function signIn(token = "access-1") {
  useAuthStore.setState({ status: "authenticated", accessToken: token, sessionExpired: false });
}

export function renderWithProviders(ui: ReactElement, { queryClient = createTestQueryClient(), withAuth = false } = {}) {
  function Wrapper({ children }: { children: ReactNode }) {
    const inner = <TooltipProvider>{children}</TooltipProvider>;
    return <QueryClientProvider client={queryClient}>{withAuth ? <AuthProvider>{inner}</AuthProvider> : inner}</QueryClientProvider>;
  }
  return { queryClient, ...render(ui, { wrapper: Wrapper }) };
}
