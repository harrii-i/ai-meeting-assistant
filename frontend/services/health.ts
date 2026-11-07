import { apiRequest } from "@/services/api-client";
import type { HealthResponse } from "@/types/api";

export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  // /health is not enveloped. 503 means "degraded" — the body still describes each dependency.
  return apiRequest<HealthResponse>("/health", { signal, auth: false, acceptStatuses: [503] });
}
