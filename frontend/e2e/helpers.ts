import { expect, type APIRequestContext, type Page } from "@playwright/test";

/** The API the frontend under test talks to (must match the build's NEXT_PUBLIC_API_URL). */
export const API_URL = (process.env.E2E_API_URL ?? "http://localhost:8020/api/v1").replace(/\/+$/, "");
export const PASSWORD = "Sup3r-secret-pass";

let counter = 0;
export function uniqueEmail(prefix = "e2e"): string {
  counter += 1;
  return `${prefix}-${Date.now()}-${counter}-${Math.random().toString(36).slice(2, 7)}@example.com`;
}

export interface TestUser {
  email: string;
  password: string;
  fullName: string;
  accessToken: string;
}

/**
 * Register through the API using the page's request context, which shares the browser
 * context's cookie jar — so the HttpOnly refresh cookie lands in the browser exactly as
 * it would after a real sign-up, and the app restores the session on load.
 */
export async function registerViaApi(page: Page, fullName = "Erin Example"): Promise<TestUser> {
  const email = uniqueEmail();
  const resp = await page.request.post(`${API_URL}/auth/register`, {
    data: { email, password: PASSWORD, full_name: fullName },
  });
  expect(resp.status(), await resp.text()).toBe(201);
  const body = await resp.json();
  return { email, password: PASSWORD, fullName, accessToken: body.data.access_token };
}

export async function createMeetingsViaApi(
  request: APIRequestContext,
  user: TestUser,
  titles: string[],
): Promise<string[]> {
  const ids: string[] = [];
  for (const title of titles) {
    const resp = await request.post(`${API_URL}/meetings`, {
      data: { title, description: `About ${title}` },
      headers: { Authorization: `Bearer ${user.accessToken}` },
    });
    expect(resp.status()).toBe(201);
    ids.push((await resp.json()).data.id);
  }
  return ids;
}

export async function expectNoHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "page should not scroll horizontally").toBeLessThanOrEqual(0);
}
