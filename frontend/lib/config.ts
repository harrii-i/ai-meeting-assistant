/**
 * Public runtime configuration. NEXT_PUBLIC_* values are inlined at build time.
 */
const apiUrl = process.env.NEXT_PUBLIC_API_URL;

if (!apiUrl) {
  // Fail loudly in dev rather than silently calling the wrong host.
  throw new Error("NEXT_PUBLIC_API_URL is not set. Copy .env.example and configure it.");
}

export const config = {
  apiUrl: apiUrl.replace(/\/+$/, ""),
} as const;
