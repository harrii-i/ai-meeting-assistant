import { config } from "@/lib/config";
import type { ApiErrorBody } from "@/types/api";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: unknown = null,
    readonly requestId: string | null = null,
    /** Parsed body, when the server responded with JSON. */
    readonly body: unknown = null,
  ) {
    super(message);
    this.name = "ApiError";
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

export interface RequestOptions extends Omit<RequestInit, "body"> {
  /** JSON-serialisable body. */
  json?: unknown;
  /**
   * Resolve successfully for these non-2xx statuses instead of throwing
   * (e.g. 503 from /health still carries a useful body).
   */
  acceptStatuses?: number[];
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { json, acceptStatuses = [], headers, ...init } = options;
  let response: Response;
  try {
    response = await fetch(`${config.apiUrl}${path}`, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(json !== undefined ? { "Content-Type": "application/json" } : {}),
        ...headers,
      },
      body: json !== undefined ? JSON.stringify(json) : undefined,
      credentials: "include",
    });
  } catch (cause) {
    throw new ApiError(0, "network_error", "Unable to reach the server. Check your connection.", cause);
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

  if (response.ok || acceptStatuses.includes(response.status)) {
    return body as T;
  }

  if (isApiErrorBody(body)) {
    const { code, message, details, request_id } = body.error;
    throw new ApiError(response.status, code, message, details, request_id, body);
  }
  throw new ApiError(response.status, "http_error", `Request failed with status ${response.status}`, null, null, body);
}
