import { vi } from "vitest";

/** Controllable stand-in for next/navigation. Tests set `pathname`, `search` and `params` and inspect `router`. */
export const navigation = {
  pathname: "/",
  search: "",
  params: {} as Record<string, string>,
  router: {
    push: vi.fn(),
    replace: vi.fn(),
    back: vi.fn(),
    refresh: vi.fn(),
    prefetch: vi.fn(),
    forward: vi.fn(),
  },
  reset() {
    this.pathname = "/";
    this.search = "";
    this.params = {};
    Object.values(this.router).forEach((fn) => fn.mockReset());
  },
};

export const mockModule = {
  useRouter: () => navigation.router,
  usePathname: () => navigation.pathname,
  useSearchParams: () => new URLSearchParams(navigation.search),
  useParams: () => navigation.params,
};
