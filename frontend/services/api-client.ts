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

  return { response, body: parseBody(await response.text()) };
}

function parseBody(text: string): unknown {
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function toApiError(status: number, body: unknown): ApiError {
  if (isApiErrorBody(body)) {
    const { code, message, details, request_id } = body.error;
    return new ApiError(status, code, message, details, request_id);
  }
  return new ApiError(status, "HTTP_ERROR", `Request failed with status ${status}`);
}

const isTokenExpired = (status: number, body: unknown) =>
  status === 401 && isApiErrorBody(body) && body.error.code === "ACCESS_TOKEN_EXPIRED";

/** Low-level request returning the parsed body as-is (no envelope unwrapping). */
export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const useAuth = options.auth ?? true;
  const token = useAuth ? useAuthStore.getState().accessToken : null;
  let { response, body } = await send(path, options, token);

  if (useAuth && isTokenExpired(response.status, body)) {
    const fresh = await refreshAccessToken({ expireOnFailure: true });
    if (fresh) ({ response, body } = await send(path, options, fresh));
  }

  if (response.ok || options.acceptStatuses?.includes(response.status)) {
    return body as T;
  }
  throw toApiError(response.status, body);
}

/** Request a JSON endpoint and return the envelope's `data`. */
export async function apiData<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const body = await apiRequest<ApiResponse<T> | null>(path, options);
  return (body?.data ?? null) as T;
}

// ---------------------------------------------------------------------------
// File uploads (XMLHttpRequest: fetch can't report upload progress)
// ---------------------------------------------------------------------------

export interface UploadOptions {
  signal?: AbortSignal;
  /** Called with the fraction (0–1) of the body sent so far. */
  onProgress?: (fraction: number) => void;
}

function sendForm(
  path: string,
  form: FormData,
  token: string | null,
  { signal, onProgress }: UploadOptions,
): Promise<{ status: number; body: unknown }> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException("Upload cancelled", "AbortError"));
      return;
    }
    const xhr = new XMLHttpRequest();
    const onAbort = () => xhr.abort();
    xhr.open("POST", `${config.apiUrl}${path}`);
    xhr.withCredentials = true;
    xhr.setRequestHeader("Accept", "application/json");
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) onProgress?.(event.loaded / event.total);
    };
    xhr.onload = () => resolve({ status: xhr.status, body: parseBody(xhr.responseText) });
    xhr.onerror = () =>
      reject(new ApiError(0, "NETWORK_ERROR", "Unable to reach the server. Check your connection."));
    xhr.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
    xhr.onloadend = () => signal?.removeEventListener("abort", onAbort);
    signal?.addEventListener("abort", onAbort, { once: true });
    xhr.send(form);
  });
}

/**
 * POST multipart form data with upload progress and return the envelope's `data`.
 * No timeout (large recordings take a while); cancel with `signal` (rejects with an AbortError).
 * Refreshes an expired access token once, like `apiRequest`.
 */
export async function apiUpload<T>(path: string, form: FormData, options: UploadOptions = {}): Promise<T> {
  let { status, body } = await sendForm(path, form, useAuthStore.getState().accessToken, options);
  if (isTokenExpired(status, body)) {
    const fresh = await refreshAccessToken({ expireOnFailure: true });
    if (fresh) {
      options.onProgress?.(0);
      ({ status, body } = await sendForm(path, form, fresh, options));
    }
  }
  if (status >= 200 && status < 300) return ((body as ApiResponse<T> | null)?.data ?? null) as T;
  throw toApiError(status, body);
}

// ---------------------------------------------------------------------------
// Streams (server-sent events over fetch: EventSource can't send the Authorization header)
// ---------------------------------------------------------------------------

function openStream(path: string, token: string | null, signal?: AbortSignal): Promise<Response> {
  const headers: Record<string, string> = { Accept: "text/event-stream" };
  if (token) headers.Authorization = `Bearer ${token}`;
  return fetch(`${config.apiUrl}${path}`, { headers, credentials: "include", cache: "no-store", signal }).catch(
    (cause: unknown) => {
      if (signal?.aborted) throw cause;
      throw new ApiError(0, "NETWORK_ERROR", "Unable to reach the server. Check your connection.", cause);
    },
  );
}

/**
 * Open a long-lived streaming GET and return the response, whose `body` the caller reads.
 * No timeout (the stream stays open); cancel with `signal`. Refreshes an expired access token
 * once, like `apiRequest`; error statuses become an `ApiError`.
 */
export async function apiStream(path: string, { signal }: { signal?: AbortSignal } = {}): Promise<Response> {
  let response = await openStream(path, useAuthStore.getState().accessToken, signal);
  if (!response.ok) {
    let body = parseBody(await response.text());
    if (isTokenExpired(response.status, body)) {
      const fresh = await refreshAccessToken({ expireOnFailure: true });
      if (fresh) {
        response = await openStream(path, fresh, signal);
        if (response.ok) return response;
        body = parseBody(await response.text());
      }
    }
    throw toApiError(response.status, body);
  }
  return response;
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
