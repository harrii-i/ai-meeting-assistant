import "@testing-library/jest-dom/vitest";

import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";

import { __resetRefreshStateForTests } from "@/services/api-client";
import { useAuthStore } from "@/stores/auth-store";
import { navigation } from "./navigation-mock";

vi.mock("next/navigation", async () => (await import("./navigation-mock")).mockModule);
vi.mock("next/link", async () => (await import("./link-mock")).mockModule);

beforeEach(() => {
  navigation.reset();
  useAuthStore.setState({ status: "loading", accessToken: null, sessionExpired: false });
  __resetRefreshStateForTests();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

// jsdom lacks these; Base UI and next-themes touch them.
if (!window.matchMedia) {
  window.matchMedia = (query: string) =>
    ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    }) as MediaQueryList;
}
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
