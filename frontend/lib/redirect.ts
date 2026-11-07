import { ROUTES } from "@/lib/constants";

/** Only allow same-app paths as post-login redirect targets (blocks `//evil.com`, `https://…`). */
export function safeNextPath(next: string | null | undefined): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return ROUTES.dashboard;
  if (next === ROUTES.login || next === ROUTES.register) return ROUTES.dashboard;
  return next;
}
