"use client";

import { CheckCircle2, Loader2, RefreshCw, XCircle } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useHealth } from "@/hooks/use-health";
import { ApiError } from "@/services/api-client";

const LABELS: Record<string, string> = { database: "PostgreSQL", redis: "Redis" };

/** Live backend connectivity panel (Phase 0 end-to-end check). */
export function SystemStatus() {
  const { data, error, isPending, isFetching, refetch } = useHealth();

  return (
    <Card className="w-full max-w-md">
      <CardHeader>
        <CardTitle>System status</CardTitle>
        <CardDescription>Live check of the API and its dependencies.</CardDescription>
        <CardAction>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void refetch()}
            disabled={isFetching}
            aria-label="Re-run health check"
          >
            <RefreshCw className={isFetching ? "animate-spin" : undefined} aria-hidden />
            Recheck
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent aria-live="polite">
        {isPending ? (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" aria-hidden /> Contacting API…
          </p>
        ) : error ? (
          <div role="alert" className="flex items-start gap-2 text-sm text-destructive">
            <XCircle className="mt-0.5 size-4 shrink-0" aria-hidden />
            <span>
              API unreachable: {error instanceof ApiError ? error.message : "Unknown error"}
            </span>
          </div>
        ) : (
          <ul className="space-y-3 text-sm">
            <li className="flex items-center justify-between">
              <span className="font-medium">API</span>
              <Badge variant={data.status === "ok" ? "secondary" : "destructive"}>
                {data.status === "ok" ? "Healthy" : "Degraded"} · v{data.version}
              </Badge>
            </li>
            {Object.entries(data.checks).map(([name, check]) => (
              <li key={name} className="flex items-center justify-between">
                <span>{LABELS[name] ?? name}</span>
                {check.status === "ok" ? (
                  <span className="flex items-center gap-1.5 text-muted-foreground">
                    <CheckCircle2 className="size-4 text-emerald-600" aria-hidden />
                    Connected · {check.latency_ms} ms
                  </span>
                ) : (
                  <span className="flex items-center gap-1.5 text-destructive">
                    <XCircle className="size-4" aria-hidden />
                    {check.error ?? "Unavailable"}
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
