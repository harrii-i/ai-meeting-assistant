"use client";

import { Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Input } from "@/components/ui/input";
import { ROUTES } from "@/lib/constants";

/** Quick search: jumps to the meetings list with the query applied server-side. */
export function HeaderSearch() {
  const router = useRouter();
  const [value, setValue] = useState("");

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    const term = value.trim();
    router.push(term ? `${ROUTES.meetings}?search=${encodeURIComponent(term)}` : ROUTES.meetings);
    setValue("");
  }

  return (
    <form role="search" onSubmit={onSubmit} className="relative hidden w-full max-w-xs md:block">
      <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
      <Input
        type="search"
        value={value}
        onChange={(e) => setValue(e.target.value)}
        placeholder="Search meetings…"
        aria-label="Search meetings"
        className="pl-8"
      />
    </form>
  );
}
