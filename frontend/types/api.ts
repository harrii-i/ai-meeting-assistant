/** Envelope wrapping every successful backend JSON response (except /health). */
export interface ApiResponse<T> {
  success: true;
  data: T;
  message: string | null;
}

/** One entry of a 422 `details` list. `loc` is e.g. ["body", "email"] or ["query", "page"]. */
export interface ValidationIssue {
  loc: (string | number)[];
  message: string;
  type: string;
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

/** `data` of paginated endpoints. */
export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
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
