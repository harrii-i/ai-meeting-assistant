import { AudioLines } from "lucide-react";
import Link from "next/link";

import { APP_NAME, ROUTES } from "@/lib/constants";
import { cn } from "@/lib/utils";

export function Logo({ className, href = ROUTES.dashboard }: { className?: string; href?: string }) {
  return (
    <Link href={href} className={cn("flex items-center gap-2 font-semibold tracking-tight", className)}>
      <span className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
        <AudioLines className="size-4" aria-hidden />
      </span>
      <span>{APP_NAME}</span>
    </Link>
  );
}
