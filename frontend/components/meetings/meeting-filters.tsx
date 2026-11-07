"use client";

import { Search, X } from "lucide-react";
import { useState } from "react";

import { OptionSelect } from "@/components/shared/option-select";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useDebouncedCallback } from "@/hooks/use-debounced-callback";
import type { MeetingListUrlState } from "@/hooks/use-meeting-list-params";
import { SEARCH_DEBOUNCE_MS, SORT_OPTIONS, STATUS_FILTERS } from "@/lib/constants";

export function MeetingFilters({
  state,
  onChange,
}: {
  state: MeetingListUrlState;
  onChange: (patch: Partial<MeetingListUrlState>) => void;
}) {
  // The input is local for instant typing; the URL (and therefore the API query) follows after a pause.
  const [input, setInput] = useState(state.search);
  const [syncedSearch, setSyncedSearch] = useState(state.search);
  const pushSearch = useDebouncedCallback((value: string) => {
    setSyncedSearch(value.trim());
    onChange({ search: value });
  }, SEARCH_DEBOUNCE_MS);

  // Follow URL changes made elsewhere (header search, back button) — but not our own echo.
  if (state.search !== syncedSearch) {
    setSyncedSearch(state.search);
    setInput(state.search);
  }

  function clearSearch() {
    pushSearch.cancel();
    setInput("");
    setSyncedSearch("");
    onChange({ search: "" });
  }

  return (
    <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
      <div className="relative flex-1">
        <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
        <Input
          type="search"
          value={input}
          onChange={(e) => {
            setInput(e.target.value);
            pushSearch(e.target.value);
          }}
          placeholder="Search by title or description…"
          aria-label="Search meetings"
          className="pr-8 pl-8"
        />
        {input && (
          <Button
            variant="ghost"
            size="icon-xs"
            className="absolute top-1/2 right-1.5 -translate-y-1/2"
            onClick={clearSearch}
            aria-label="Clear search"
          >
            <X aria-hidden />
          </Button>
        )}
      </div>
      <div className="grid grid-cols-2 gap-2 sm:flex">
        <OptionSelect
          aria-label="Filter by status"
          className="sm:w-40"
          options={STATUS_FILTERS}
          value={state.status}
          onChange={(status) => onChange({ status })}
        />
        <OptionSelect
          aria-label="Sort meetings"
          className="sm:w-44"
          options={SORT_OPTIONS}
          value={state.sort}
          onChange={(sort) => onChange({ sort })}
        />
      </div>
    </div>
  );
}
