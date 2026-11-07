/**
 * The single gateway for all backend communication.
 *
 * - Base URL from `NEXT_PUBLIC_API_URL` (lib/config).
 * - Sends `credentials: "include"` so the HttpOnly refresh cookie reaches /auth/*.
 * - Attaches the in-memory access token as `Authorization: Bearer …`.
 * - Unwraps the `{success, data, message}` envelope (`apiData`).
 * - Turns every failure into an `ApiError` with the backend's stable `code`.
 * - On `401 ACCESS_TOKEN_EXPIRED`, refreshes the session once (single-flight,
 *   shared by concurrent requests) and retries the request; if the refresh
 *   fails the session is cleared as expired.
 * - Aborts requests after a timeout.
 */
import { config } from "@/lib/config";
import { useAuthStore } from "@/stores/auth-store";
import type { ApiErrorBody, ApiResponse, ValidationIssue } from "@/types/api";
import type { AuthSession } from "@/types/auth";

export const DEFAULT_TIMEOUT_MS = 15_000;

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: unknown = null,
    readonly requestId: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }

  /** Field-level validation issues of a 422 response. */
  get validationIssues(): ValidationIssue[] {
    return this.code === "VALIDATION_ERROR" && Array.isArray(this.details) ? (this.details as ValidationIssue[]) : [];
  }

  get isNetworkError(): boolean {
    return this.code === "NETWORK_ERROR" || this.code === "TIMEOUT";
  }
}

function isApiErrorBody(value: unknown): value is ApiErrorBody {
  return (
    typeof value === "object" &&
    value !== null &&
    "error" in value &&
    typeof (value as ApiErrorBody).error?.code === "string"
  );
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  /** JSON-serialisable body. */
  json?: unknown;
  /** Query string; arrays become repeated keys (`status=a&status=b`), empty values are dropped. */
  query?: Record<string, string | number | readonly string[] | undefined | null>;
  signal?: AbortSignal;
  /** Send the access token and refresh on expiry (default true). */
  auth?: boolean;
  timeoutMs?: number;
  /** Resolve successfully for these non-2xx statuses (e.g. 503 from /health still has a useful body). */
  acceptStatuses?: number[];
}

export function buildQuery(query: RequestOptions["query"]): string {
  if (!query) return "";
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) value.forEach((v) => params.append(key, v));
    else params.append(key, String(value));
  }
  const qs = params.toString();
  return qs ? `?${qs}` : "";
}

/** Combine the caller's signal with a timeout; reports which one fired. */
function withTimeout(signal: AbortSignal | undefined, timeoutMs: number) {
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const onAbort = () => controller.abort();
  if (signal?.aborted) controller.abort();
  signal?.addEventListener("abort", onAbort, { once: true });
  return {
    signal: controller.signal,
    didTimeOut: () => timedOut,
    dispose: () => {
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
    },
  };
}

async function send(path: string, options: RequestOptions, token: string | null): Promise<{ response: Response; body: unknown }> {
  const { method = "GET", json, query, signal, timeoutMs = DEFAULT_TIMEOUT_MS } = options;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (json !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;

  const timeout = withTimeout(signal, timeoutMs);
  let response: Response;
  try {
    response = await fetch(`${config.apiUrl}${path}${buildQuery(query)}`, {
      method,
      headers,
      body: json !== undefined ? JSON.stringify(json) : undefined,
      credentials: "include",
      cache: "no-store",
      signal: timeout.signal,
    });
  } catch (cause) {
    if (timeout.didTimeOut()) {
      throw new ApiError(0, "TIMEOUT", "The server took too long to respond. Please try again.", cause);
    }
    if (signal?.aborted) throw cause; // caller cancelled (e.g. TanStack Query) — not an app error
    throw new ApiError(0, "NETWORK_ERROR", "Unable to reach the server. Check your connection.", cause);
  } finally {
    timeout.dispose();
  }

  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }
  return { response, body };
}

function toApiError(response: Response, body: unknown): ApiError {
  if (isApiErrorBody(body)) {
    const { code, message, details, request_id } = body.error;
    return new ApiError(response.status, code, message, details, request_id);
  }
  return new ApiError(response.status, "HTTP_ERROR", `Request failed with status ${response.status}`);
}

/** Low-level request returning the parsed body as-is (no envelope unwrapping). */
export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const useAuth = options.auth ?? true;
  const token = useAuth ? useAuthStore.getState().accessToken : null;
  let { response, body } = await send(path, options, token);

  if (useAuth && response.status === 401 && isApiErrorBody(body) && body.error.code === "ACCESS_TOKEN_EXPIRED") {
    const fresh = await refreshAccessToken({ expireOnFailure: true });
    if (fresh) ({ response, body } = await send(path, options, fresh));
  }

  if (response.ok || options.acceptStatuses?.includes(response.status)) {
    return body as T;
  }
  throw toApiError(response, body);
}

/** Request a JSON endpoint and return the envelope's `data`. */
export async function apiData<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const body = await apiRequest<ApiResponse<T> | null>(path, options);
  return (body?.data ?? null) as T;
}

// ---------------------------------------------------------------------------
// Session refresh (single-flight)
// ---------------------------------------------------------------------------

let inflightRefresh: Promise<AuthSession | null> | null = null;

/**
 * Exchange the refresh cookie for a new session. Concurrent callers share one
 * request (the backend rotates the token on every use). Resolves to null — never
 * throws — when there is no valid session.
 */
export function refreshSession(): Promise<AuthSession | null> {
  inflightRefresh ??= (async () => {
    try {
      const session = await apiData<AuthSession>("/auth/refresh", { method: "POST", auth: false });
      useAuthStore.getState().setAccessToken(session.access_token);
      return session;
    } catch (error) {
      // Network trouble isn't proof the session is gone; let the caller decide.
      if (error instanceof ApiError && error.isNetworkError) throw error;
      return null;
    } finally {
      inflightRefresh = null;
    }
  })();
  return inflightRefresh;
}

async function refreshAccessToken({ expireOnFailure }: { expireOnFailure: boolean }): Promise<string | null> {
  const session = await refreshSession();
  if (session) return session.access_token;
  if (expireOnFailure) useAuthStore.getState().clearSession({ expired: true });
  return null;
}

/** Test hook: forget any in-flight refresh. */
export function __resetRefreshStateForTests() {
  inflightRefresh = null;
}
