# ARIA Frontend Wrapper

Next.js frontend for ARIA backend APIs:

- Documents upload and ingestion tracking
- Streaming chat over SSE with tool-call timeline
- Graph exploration and NL graph query
- Citation/source inspection panel

## Requirements

- Node.js 20+
- ARIA backend running on `http://127.0.0.1:8000`

## Environment

Create `frontend/.env.local`:

```bash
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000
```

## API Type Generation

Generate from committed snapshot:

```bash
npm run generate:api
```

Generate directly from live backend OpenAPI:

```bash
npm run generate:api:url
```

## Local Development

```bash
npm install
npm run dev
```

Open `http://localhost:3000`.

## Quality Checks

```bash
npm run lint
npm run typecheck
npm run build
```

Or run all checks in one command:

```bash
npm run check
```

## End-to-End Manual Smoke Flow

1. Open `http://localhost:3000/documents` and upload a file.
2. Wait until document status becomes `completed`.
3. Open `http://localhost:3000/chat`, send a prompt, and verify streamed answer plus tool steps.
4. Click citation chips like `[1]` and confirm source chunk details in the right panel.
5. Open `http://localhost:3000/graph`, run an entity expansion and one NL graph query.
