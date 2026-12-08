# AI Governance - web front end

Next.js (App Router) + TypeScript + Tailwind + shadcn/ui for the AI-governance demo.

## Run

```bash
cd frontend
npm install
cp .env.local.example .env.local   # optional; defaults to http://localhost:8000
npm run dev                        # http://localhost:3000
```

The API must be running (default `http://localhost:8000`, CORS allows `http://localhost:3000`).
Set `NEXT_PUBLIC_API_URL` to point somewhere else.

Production check: `npm run build && npm start`. Lint and types: `npm run lint`, `npx tsc --noEmit`.

## Demo accounts (password `demo1234`)

| Account | Role | Can do |
| --- | --- | --- |
| admin@acme.test | admin | everything, including escalated reviews and API keys |
| consultant@acme.test | consultant | upload, scan, run checks, decide pending reviews |
| viewer@acme.test | client viewer | read-only |
| consultant@globex.test | consultant | a different tenant (Globex Retail) |

The login page has one-click buttons for the first three.

## Layout

- `src/app/(app)/*` - authenticated pages: dashboard, documents, inventory, review, connectors, audit, observability, evals
- `src/lib/api.ts` - typed fetch wrapper (adds the Bearer token, parses `{detail}`, logs out on 401)
- `src/lib/auth.tsx` - auth context; the token lives in `localStorage`
- `src/hooks/use-api.ts` - small data hook with optional polling
- `src/components/ui/*` - shadcn/ui components; `src/components/app/*` - app shell and shared pieces
