/** Envelope wrapping every successful backend JSON response (except /health). */
export interface ApiResponse<T> {
  success: true;
  data: T;
  message: string | null;
}

/** Structured error body returned by every failing backend endpoint. `code` is UPPER_SNAKE_CASE. */
export interface ApiErrorBody {
  success: false;
  error: {
    code: string;
    message: string;
    details: unknown;
    request_id: string | null;
  };
}

export type DependencyStatus = "ok" | "error";

export interface DependencyCheck {
  status: DependencyStatus;
  latency_ms: number | null;
  error: string | null;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  version: string;
  environment: string;
  checks: Record<string, DependencyCheck>;
}
