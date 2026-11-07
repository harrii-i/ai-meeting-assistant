"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useMemo } from "react";

import {
  MEETINGS_PAGE_SIZE,
  SORT_OPTIONS,
  STATUS_FILTERS,
  type SortValue,
  type StatusFilterValue,
} from "@/lib/constants";
import type { MeetingListParams } from "@/types/meeting";

export interface MeetingListUrlState {
  search: string;
  status: StatusFilterValue;
  sort: SortValue;
  page: number;
}

const DEFAULTS: MeetingListUrlState = { search: "", status: "all", sort: "newest", page: 1 };

function parse(params: URLSearchParams): MeetingListUrlState {
  const status = params.get("status");
  const sort = params.get("sort");
  const page = Number.parseInt(params.get("page") ?? "", 10);
  return {
    search: params.get("search") ?? "",
    status: STATUS_FILTERS.some((f) => f.value === status) ? (status as StatusFilterValue) : DEFAULTS.status,
    sort: SORT_OPTIONS.some((o) => o.value === sort) ? (sort as SortValue) : DEFAULTS.sort,
    page: Number.isFinite(page) && page > 0 ? page : 1,
  };
}

export function toApiParams(state: MeetingListUrlState): MeetingListParams {
  const sort = SORT_OPTIONS.find((o) => o.value === state.sort) ?? SORT_OPTIONS[0];
  const filter = STATUS_FILTERS.find((f) => f.value === state.status) ?? STATUS_FILTERS[0];
  return {
    page: state.page,
    page_size: MEETINGS_PAGE_SIZE,
    search: state.search.trim() || undefined,
    status: filter.statuses.length ? [...filter.statuses] : undefined,
    sort_by: sort.sort_by,
    sort_order: sort.sort_order,
  };
}

/**
 * Meetings-list filters live in the URL (?search=&status=&sort=&page=) so they survive
 * reloads, back/forward navigation and opening a meeting and coming back.
 */
export function useMeetingListParams() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const state = useMemo(() => parse(new URLSearchParams(searchParams.toString())), [searchParams]);

  const update = useCallback(
    (patch: Partial<MeetingListUrlState>) => {
      // Any change other than paging returns to page 1.
      const next = { ...state, ...patch, page: patch.page ?? 1 };
      const qs = new URLSearchParams();
      if (next.search.trim()) qs.set("search", next.search.trim());
      if (next.status !== DEFAULTS.status) qs.set("status", next.status);
      if (next.sort !== DEFAULTS.sort) qs.set("sort", next.sort);
      if (next.page > 1) qs.set("page", String(next.page));
      const query = qs.toString();
      router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
    },
    [state, router, pathname],
  );

  const isFiltered = state.search.trim() !== "" || state.status !== DEFAULTS.status;
  return { state, update, isFiltered, reset: () => update({ ...DEFAULTS }) };
}
