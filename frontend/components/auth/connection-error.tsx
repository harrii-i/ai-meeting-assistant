"use client";

import { ErrorState } from "@/components/shared/states";
import { useAuthBootstrap } from "@/providers/auth-provider";

/** Shown when the session couldn't be restored because the API is unreachable. */
export function ConnectionError() {
  const { bootError, retryBootstrap } = useAuthBootstrap();
  return (
    <div className="flex min-h-svh flex-1 items-center justify-center p-4">
      <ErrorState error={bootError} onRetry={retryBootstrap} title="Can't reach MeetScribe" className="w-full max-w-md" />
    </div>
  );
}
