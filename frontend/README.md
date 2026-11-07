# Frontend

Next.js 16 (App Router, `cacheComponents`), TypeScript strict, Tailwind v4, shadcn/ui on Base UI,
TanStack Query, Zustand, React Hook Form + Zod. Architecture: [docs/architecture.md](../docs/architecture.md#frontend-architecture).
Setup: [docs/setup-guide.md](../docs/setup-guide.md).

```bash
npm run dev         # dev server (needs NEXT_PUBLIC_API_URL in .env.local)
npm run lint        # eslint
npm run typecheck   # next typegen + tsc --noEmit
npm test            # Vitest unit + component tests
npm run build       # production build (standalone)
npm run test:e2e    # Playwright against a running stack — see the setup guide
```

All backend calls go through `services/api-client.ts`. Server data lives in TanStack Query;
`stores/auth-store.ts` holds only the in-memory access token and session status.
