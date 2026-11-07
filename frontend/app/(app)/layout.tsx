import { Suspense, type ReactNode } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import { AppShell } from "@/components/layout/app-shell";
import { FullPageLoader } from "@/components/shared/states";

export default function AppLayout({ children }: { children: ReactNode }) {
  // Everything below depends on the client-side session and the URL, so the prerendered
  // shell is just the loader; the guard and app stream in on the client.
  return (
    <Suspense fallback={<FullPageLoader />}>
      <AuthGuard>
        <AppShell>{children}</AppShell>
      </AuthGuard>
    </Suspense>
  );
}
