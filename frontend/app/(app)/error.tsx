"use client";

import { ErrorState } from "@/components/shared/states";

/** Last-resort boundary for unexpected render errors inside the app shell. */
export default function AppError({ error, retry }: { error: unknown; retry: () => void }) {
  return <ErrorState error={error} onRetry={retry} title="This page failed to load" className="my-10" />;
}
