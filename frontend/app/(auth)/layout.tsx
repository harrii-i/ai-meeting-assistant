import { CheckCircle2 } from "lucide-react";
import type { ReactNode } from "react";

import { Logo } from "@/components/shared/logo";
import { ROUTES } from "@/lib/constants";

const HIGHLIGHTS = [
  "Transcripts with speaker labels and timestamps",
  "Summaries, decisions and action items",
  "Search and chat across every meeting",
];

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-svh flex-1 lg:grid-cols-2">
      <aside className="hidden flex-col justify-between bg-muted/40 p-10 lg:flex">
        <Logo href={ROUTES.home} />
        <div className="max-w-md space-y-6">
          <h2 className="text-3xl font-semibold tracking-tight text-balance">
            Turn every meeting into searchable, shareable knowledge.
          </h2>
          <ul className="space-y-3 text-sm text-muted-foreground">
            {HIGHLIGHTS.map((item) => (
              <li key={item} className="flex items-center gap-2">
                <CheckCircle2 className="size-4 text-primary" aria-hidden />
                {item}
              </li>
            ))}
          </ul>
        </div>
        <p className="text-xs text-muted-foreground">Your recordings stay private to your account.</p>
      </aside>
      <main className="flex flex-col items-center justify-center px-4 py-10 sm:px-6">
        <Logo href={ROUTES.home} className="mb-8 lg:hidden" />
        <div className="w-full max-w-sm">{children}</div>
      </main>
    </div>
  );
}
