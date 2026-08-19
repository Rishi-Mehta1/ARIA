# ARIA - Testing Guide

> Last updated: Phase 6 - Orchestration Agent (6.1-6.4)
> Platform: Windows (PowerShell) · Python 3.11 · Local uvicorn server

---

## Table of Contents
- [Phase 6 - Orchestration Agent (Industry Runbook)](#phase-6-orchestration-agent-industry-runbook)
- [Task 1.1 - Repo & Environment Setup](#task-11)
- [Task 1.2 - FastAPI Skeleton](#task-12)
- [Task 1.3 - Database & Storage Setup](#task-13)
- [Task 1.4 - Config & Secrets Management](#task-14)

---

## Task 1.1 - Repo & Environment Setup {#task-11}

**What this verifies:** The ARIA workspace is initialized, dependencies install cleanly, and the baseline project is ready for local development.

**Prerequisites:**
- Python 3.11 installed and available on PATH
- Docker Desktop installed

---

### Step 1 - Navigate to project root

```powershell
cd C:\Users\mehta\Desktop\GenAIProject\aria
```

> ✅ Expected: Terminal is at the ARIA project root.

---

### Step 2 - Create and activate virtual environment

```powershell
python -m venv .venv
```

> ✅ Expected: A `.venv` directory is created.

```powershell
.\.venv\Scripts\Activate.ps1
```

> ✅ Expected: Prompt prefixes with `(.venv)`.
> ⚠️ If activation is blocked, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` and retry.

---

### Step 3 - Install dependencies

```powershell
pip install --upgrade pip
```

> ✅ Expected: Pip upgrades successfully.

```powershell
pip install -r requirements.txt
```

> ✅ Expected: All ARIA dependencies install with no fatal errors.
> ⚠️ If installation fails, confirm you are still in `(.venv)` and rerun.

---

### ✅ Task 1.1 Complete

Environment is ready. Proceed to **Task 1.2 - FastAPI Skeleton**.

---

## Task 1.2 - FastAPI Skeleton {#task-12}

**What this verifies:** FastAPI app bootstraps correctly, versioned routers are mounted, middleware is active, and basic endpoint contract is available.

**Prerequisites:**
- Task 1.1 complete
- Virtual environment activated

---

### Step 1 - Start API server

```powershell
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

> ✅ Expected: Uvicorn starts and serves `http://0.0.0.0:8000`.
> ⚠️ If startup fails, inspect the first traceback line to identify missing config or imports.

---

### Step 2 - Verify health endpoint

```powershell
curl http://127.0.0.1:8000/health
```

> ✅ Expected response contains `status`, `env`, `version`, `embedding_model`, `llm_model`, and `services`.

---

### Step 3 - Verify placeholder routers

```powershell
curl http://127.0.0.1:8000/api/v1/ingest/
```

> ✅ Expected: `{"message":"ingest router live"}`

```powershell
curl http://127.0.0.1:8000/api/v1/query/
```

> ✅ Expected: `{"message":"query router live"}`

```powershell
curl http://127.0.0.1:8000/api/v1/chat/
```

> ✅ Expected: `{"message":"chat router live"}`

```powershell
curl http://127.0.0.1:8000/api/v1/graph/
```

> ✅ Expected: `{"message":"graph router live"}`

---

### Step 4 - Verify OpenAPI docs

```powershell
start http://127.0.0.1:8000/docs
```

> ✅ Expected: Swagger UI opens and lists the health endpoint and four placeholder routers.

---

### ✅ Task 1.2 Complete

API foundation is working. Proceed to **Task 1.3 - Database & Storage Setup**.


---

## Task 4.4 - Graph & Explore Endpoints {#task-44}

**What this verifies:** Graph exploration endpoints and query-graph endpoint return visualization-ready JSON (`nodes` + `edges`) for direct React Flow / D3 rendering.

**Prerequisites:**
- Populated Neo4j graph (at least one ingested `completed` document with extracted entities)
- API running at `http://127.0.0.1:8000`
- `.venv` activated

---

### Step 1 - Get overview and pick real entities

```powershell
curl "http://127.0.0.1:8000/api/v1/graph/overview"
```

> ✅ Expected: response includes `graph`, `stats`, `entity_types`, and `top_entities`.
> ✅ Use two names from `top_entities` in subsequent explore/path tests.

---

### Step 2 - Explore graph via POST (1-hop then 2-hop)

1-hop:

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/graph/explore" -H "Content-Type: application/json" -d "{\"entity_name\":\"OpenAI\",\"hop_depth\":1,\"limit\":100,\"layout_hint\":\"force\"}"
```

2-hop:

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/graph/explore" -H "Content-Type: application/json" -d "{\"entity_name\":\"OpenAI\",\"hop_depth\":2,\"limit\":100,\"layout_hint\":\"force\"}"
```

> ✅ Expected: 2-hop generally returns equal or higher `total_nodes` / `total_edges` than 1-hop.

---

### Step 3 - Explore graph via quick GET endpoint

```powershell
curl "http://127.0.0.1:8000/api/v1/graph/explore/OpenAI?hop_depth=1&limit=100"
```

> ✅ Expected: same response shape as POST `/graph/explore` (`ExploreResponse`).

---

### Step 4 - Path visualization between two connected entities

```powershell
curl "http://127.0.0.1:8000/api/v1/graph/path-viz?source=OpenAI&target=Sam%20Altman&max_hops=3"
```

> ✅ Expected: `VizGraph` response with non-empty `nodes` and `edges` when a path exists.
> ✅ If no path exists within `max_hops`, API returns `404`.

---

### Step 5 - Query router graph endpoint without answer generation

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/graph" -H "Content-Type: application/json" -d "{\"query\":\"Tell me about OpenAI\",\"max_hops\":2,\"limit\":50,\"return_viz\":true,\"answer_query\":false}"
```

> ✅ Expected: `nl_result` is populated and `viz_graph` is non-null.
> ✅ Expected: `answer` is `null` when `answer_query=false`.

---

### Step 6 - Query router graph endpoint with graph-only answer generation

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/graph" -H "Content-Type: application/json" -d "{\"query\":\"Tell me about OpenAI\",\"max_hops\":2,\"limit\":50,\"return_viz\":true,\"answer_query\":true,\"include_reasoning\":true}"
```

> ✅ Expected: `answer` is non-empty and generated from graph context serialization.
> ✅ Expected: `reasoning` present when provider supports reasoning output.

---

### Expected VizGraph JSON shape

```json
{
	"nodes": [
		{
			"id": "OpenAI",
			"label": "OpenAI",
			"entity_type": "ORGANIZATION",
			"description": null,
			"doc_count": 3,
			"properties": {}
		}
	],
	"edges": [
		{
			"id": "OpenAI__FOUNDED_BY__Sam Altman",
			"source": "OpenAI",
			"target": "Sam Altman",
			"label": "FOUNDED_BY",
			"context": null,
			"doc_id": "doc-1",
			"properties": {}
		}
	],
	"total_nodes": 1,
	"total_edges": 1,
	"center_node": "OpenAI",
	"hop_depth": 1,
	"layout_hint": "radial"
}
```

---

### ⚠️ Notes

- `layout_hint` is a frontend suggestion for Phase 8 only; it does not change API payload content.
- `GET /graph/overview` may be slower on large graphs because it builds a top-entity sample graph.
- URL-encode spaces in entity names, for example: `GET /graph/explore/Sam%20Altman`.

---

### Step 7 - Run Task 4.4 tests

```powershell
pytest tests/test_viz_builder.py tests/test_graph_explore.py -v
pytest tests/test_viz_builder.py tests/test_graph_explore.py -v -m integration
```

> ✅ Expected: unit tests pass.
> ✅ Expected: integration tests pass with live Neo4j/OpenRouter, otherwise skip with explicit reason.

---

### Step 8 - Quick verification checklist (implementation sign-off)

Mark Task 4.4 as verified only when all checks below pass:

- `GET /api/v1/graph/overview` returns `200` and contains: `graph.nodes`, `graph.edges`, `stats`, `entity_types`, `top_entities`.
- `POST /api/v1/graph/explore` returns `200` and `graph.total_nodes > 0` for at least one real entity.
- `GET /api/v1/graph/explore/{entity_name}` returns `200` and the same response contract as POST.
- `GET /api/v1/graph/path-viz` returns either `200` with VizGraph or `404` with `No path found` (both are valid behaviors).
- `POST /api/v1/query/graph` with `return_viz=true` returns non-null `viz_graph`.
- `POST /api/v1/query/graph` with `answer_query=true` returns non-empty `answer` (when graph result is present).

---

### Optional - single-run PowerShell verification flow

Use this as a practical end-to-end validation script in sequence:

```powershell
$overview = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/graph/overview" -Method Get
$entityA = $overview.top_entities[0].id
$entityB = $overview.top_entities[1].id

$explore1 = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/graph/explore" -Method Post -ContentType "application/json" -Body (@{
	entity_name = $entityA
	hop_depth = 1
	limit = 100
	layout_hint = "force"
} | ConvertTo-Json)

$explore2 = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/graph/explore" -Method Post -ContentType "application/json" -Body (@{
	entity_name = $entityA
	hop_depth = 2
	limit = 100
	layout_hint = "force"
} | ConvertTo-Json)

$exploreGet = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/graph/explore/$([uri]::EscapeDataString($entityA))?hop_depth=1&limit=100" -Method Get

try {
	$pathViz = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/graph/path-viz?source=$([uri]::EscapeDataString($entityA))&target=$([uri]::EscapeDataString($entityB))&max_hops=3" -Method Get
	"Path-Viz: 200 (path found)"
} catch {
	"Path-Viz: expected 404 or 200 depending on connectivity between sampled entities"
}

$queryGraphViz = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/query/graph" -Method Post -ContentType "application/json" -Body (@{
	query = "Tell me about $entityA"
	max_hops = 2
	limit = 50
	return_viz = $true
	answer_query = $false
} | ConvertTo-Json)

$queryGraphAnswer = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/query/graph" -Method Post -ContentType "application/json" -Body (@{
	query = "Tell me about $entityA"
	max_hops = 2
	limit = 50
	return_viz = $true
	answer_query = $true
	include_reasoning = $true
} | ConvertTo-Json)

"Overview nodes: $($overview.graph.total_nodes)"
"Explore 1-hop nodes: $($explore1.graph.total_nodes)"
"Explore 2-hop nodes: $($explore2.graph.total_nodes)"
"Query-Graph viz present: $([bool]$queryGraphViz.viz_graph)"
"Query-Graph answer present: $([string]::IsNullOrWhiteSpace($queryGraphAnswer.answer) -eq $false)"
```

---

### ✅ Task 4.4 Complete

Graph exploration and graph-query APIs are now visualization-ready and can feed Phase 8 graph UI components without additional transformation.

---

## Last Iteration Validation - Task 4.3 Graph + RAG Fusion {#task-43-latest}

**What this verifies:** The latest implementation (`POST /api/v1/query/fusion`) retrieves RAG and graph context in parallel, fuses both into one grounded context window, and returns a single answer with fusion telemetry.

**Prerequisites:**
- At least one `completed` document exists in ingest registry
- Neo4j graph has extracted entities/relations
- API server is running at `http://127.0.0.1:8000`
- `.venv` is active

---

### Step 1 - Confirm graph is populated

```powershell
curl "http://127.0.0.1:8000/api/v1/graph/stats"
```

> ✅ Expected: `entity_count > 0` and `relation_count > 0`.

---

### Step 2 - Execute fusion from Swagger (primary test)

Open Swagger and run `POST /api/v1/query/fusion` with:

```json
{
	"query": "How is Rishi Mehta connected to Gujarat?",
	"top_k": 10,
	"top_n_rerank": 5,
	"score_threshold": 0.0,
	"filters": {},
	"use_hybrid": true,
	"semantic_weight": 0.7,
	"bm25_weight": 0.3,
	"max_total_chars": 14000,
	"rag_char_budget": 9000,
	"graph_char_budget": 4000,
	"graph_first": false,
	"include_reasoning": false,
	"include_sources": true,
	"run_graph": true
}
```

> ✅ Expected:
- HTTP 200
- `fusion_strategy` is typically `"fused"` when both sources are available
- `resolved_entities` is non-empty for graph-aware questions
- `rag_retrieval_ms`, `graph_retrieval_ms`, `fusion_ms`, `generate_ms`, `total_ms` are present

---

### Step 3 - Validate fallback behavior (`run_graph=false`)

Run the same endpoint with:

```json
{
	"query": "How is Rishi Mehta connected to Gujarat?",
	"run_graph": false
}
```

> ✅ Expected: response still succeeds and `fusion_strategy` becomes `"rag_only"`.

---

### Step 4 - Validate context ordering switch (`graph_first=true`)

Run two calls with same query:
- call A: `graph_first=false`
- call B: `graph_first=true`

> ✅ Expected: both responses are valid; call B prioritizes graph context first during generation.

---

### Step 5 - Compare answer quality against `/query/rag`

Run the same question on:
- `POST /api/v1/query/rag`
- `POST /api/v1/query/fusion`

> ✅ Expected: fusion answer includes relational graph signals when available, while rag-only answer relies on document chunks only.

---

### Step 6 - Execute latest test suites

```powershell
pytest tests/test_fusion_context.py tests/test_fusion_pipeline.py -v
```

```powershell
pytest tests/test_fusion_pipeline.py -v -m integration
```

> ✅ Expected: unit tests pass. Integration tests pass when live services/keys are available, otherwise skip with explicit reason.

---

### ⚠️ Troubleshooting (latest iteration)

- If `fusion_strategy` is `"rag_only"` unexpectedly, verify `/api/v1/graph/stats` is non-zero.
- If `graph_retrieval_ms` is high on first call, Neo4j Aura may be cold-starting.
- If answers look truncated, increase `rag_char_budget` and `graph_char_budget` while keeping `max_total_chars` high enough.

---

### ✅ Latest Iteration Complete

Task 4.3 fusion is validated when fused responses, strategy toggles, and timing fields behave as above.
---

## Task 4.3 - Graph + RAG Fusion {#task-43}

**What this verifies:** `POST /api/v1/query/fusion` concurrently retrieves RAG chunks and graph results, fuses both into a unified context, and returns a grounded answer with fusion metadata.

**Prerequisites:**
- At least one `completed` document with entities persisted in Neo4j
- Qdrant reachable
- OpenRouter key configured in `.env`
- Virtual environment activated (`.venv`)

---

### Step 1 - Start API and open Swagger

```powershell
cd C:\Users\mehta\Desktop\GenAIProject\aria
.\.venv\Scripts\Activate.ps1
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

```powershell
start http://127.0.0.1:8000/docs
```

> ✅ Expected: Swagger shows `POST /api/v1/query/fusion`.

---

### Step 2 - Call fusion with graph enabled

In Swagger `POST /api/v1/query/fusion`, run:

```json
{
	"query": "How is Rishi Mehta connected to Gujarat?",
	"top_k": 10,
	"top_n_rerank": 5,
	"score_threshold": 0.0,
	"filters": {},
	"use_hybrid": true,
	"semantic_weight": 0.7,
	"bm25_weight": 0.3,
	"max_total_chars": 14000,
	"rag_char_budget": 9000,
	"graph_char_budget": 4000,
	"graph_first": false,
	"include_reasoning": false,
	"include_sources": true,
	"run_graph": true
}
```

> ✅ Expected: `fusion_strategy` is `"fused"` when both graph and document context are available.

---

### Step 3 - Compare fusion vs rag

Call the same question on:
- `POST /api/v1/query/rag`
- `POST /api/v1/query/fusion`

> ✅ Expected: fusion answer includes relational cues from graph context where relevant.

---

### Step 4 - Toggle graph retrieval off

Run `POST /api/v1/query/fusion` with:

```json
{
	"query": "How is Rishi Mehta connected to Gujarat?",
	"run_graph": false
}
```

> ✅ Expected: `fusion_strategy` becomes `"rag_only"` and answer still returns.

---

### Step 5 - Toggle graph-first ordering

Run twice with same query:
- `graph_first = false`
- `graph_first = true`

> ✅ Expected: both requests succeed and context ordering changes internally (graph section precedes document section when enabled).

---

### FusionResponse JSON shape

```json
{
	"query": "How is Rishi Mehta connected to Gujarat?",
	"answer": "...",
	"reasoning": null,
	"sources": [
		{
			"citation_index": 1,
			"chunk_id": "...",
			"doc_id": "...",
			"filename": "...",
			"source_url": null,
			"char_start": 0,
			"char_end": 300,
			"score": 0.91
		}
	],
	"citation_map": {
		"1": {
			"chunk_id": "...",
			"doc_id": "...",
			"text": "...",
			"score": 0.91,
			"chunk_index": 0,
			"char_start": 0,
			"char_end": 300,
			"filename": "...",
			"doc_type": "txt",
			"source_url": null,
			"page_count": null,
			"metadata": {}
		}
	},
	"fusion_strategy": "fused",
	"graph_intent": "find_connection",
	"graph_confidence": 0.92,
	"resolved_entities": ["Rishi Mehta", "Gujarat"],
	"unresolved_entities": [],
	"rag_retrieval_ms": 65,
	"graph_retrieval_ms": 44,
	"fusion_ms": 3,
	"generate_ms": 290,
	"total_ms": 358,
	"rag_chunks_used": 5,
	"graph_entities_used": 3,
	"graph_relations_used": 2,
	"llm_model": "openrouter/<model>"
}
```

---

### Timing comparison

| Endpoint | Avg Response Time | Context Sources |
|---|---|---|
| `/query/rag` | ~Xs | RAG only |
| `/query/fusion` | ~Xs | RAG + Graph (concurrent) |

---

### ⚠️ Notes

- If `fusion_strategy == "rag_only"` unexpectedly, verify graph data exists via `GET /api/v1/graph/stats`.
- If `graph_retrieval_ms` is very high, Neo4j Aura free tier may be sleeping; first request often warms the instance.
- If answer appears truncated, increase `rag_char_budget` and/or `graph_char_budget` (while respecting `max_total_chars`).

---

### Step 6 - Run Task 4.3 tests

```powershell
pytest tests/test_fusion_context.py tests/test_fusion_pipeline.py -v
```

```powershell
pytest tests/test_fusion_pipeline.py -v -m integration
```

> ✅ Expected: unit and integration suites pass.

---

### ✅ Task 4.3 Complete

Fusion query is now the highest-capability endpoint for grounded answering across both unstructured chunks and structured graph relationships.

---

## Task 1.3 - Database & Storage Setup {#task-13}

**What this verifies:** Qdrant is running via Docker, Neo4j cloud is reachable, local storage directories are created, and all three are confirmed through health and tests.

**Prerequisites:**
- Docker Desktop is running
- `.env` has valid `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`
- Virtual environment is activated

---

### Step 1 - Navigate to project root

```powershell
cd C:\Users\mehta\Desktop\GenAIProject\aria
```

> ✅ Expected: Terminal is at the ARIA project root.

---

### Step 2 - Start Qdrant via Docker

```powershell
docker-compose up -d
```

> ✅ Expected: Output shows the `qdrant` service started with no errors.

```powershell
docker-compose ps
```

> ✅ Expected: `qdrant` is `running` and port `6333` is mapped.
> ⚠️ If `qdrant` is not running, check Docker Desktop status and rerun `docker-compose up -d`.

---

### Step 3 - Start the API server

```powershell
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

> ✅ Expected: Startup logs show local storage init, Qdrant collection check, Neo4j constraint init, and embedding preload.
> ⚠️ If Neo4j init fails, verify `NEO4J_URI` and credentials in `.env`.

---

### Step 4 - Verify /health endpoint

```powershell
curl http://127.0.0.1:8000/health
```

> ✅ Expected response `200 OK`:
> ```json
> {
>   "status": "ok",
>   "env": "development",
>   "version": "0.1.0",
>   "embedding_model": "all-MiniLM-L6-v2",
>   "llm_model": "openai/gpt-oss-120b:free",
>   "services": {
>     "qdrant": "connected",
>     "neo4j": "connected"
>   }
> }
> ```
> ⚠️ If either service is `unreachable`, inspect startup logs for the exact connector error.

---

### Step 5 - Verify Qdrant collection in dashboard

```powershell
start http://localhost:6333/dashboard
```

> ✅ Expected: Qdrant dashboard opens.
> Navigate to Collections and confirm `aria_documents` exists.

---

### Step 6 - Verify Neo4j constraints

Run this in Neo4j Aura Query tab:

```cypher
SHOW CONSTRAINTS
```

> ✅ Expected: Constraints exist for `Entity.name` and `Document.doc_id` uniqueness.

---

### Step 7 - Verify local storage directories

```powershell
dir .\storage
```

> ✅ Expected:
> ```
> uploads
> tmp
> ```

---

### Step 8 - Run storage integration tests

```powershell
pytest tests/test_database.py -v
```

> ✅ Expected: all database/storage tests pass.
> ⚠️ If tests fail, confirm Qdrant and Neo4j connectivity before debugging code.

---

### ✅ Task 1.3 Complete

Storage and graph backends are wired. Proceed to **Task 1.4 - Config & Secrets Management**.

---

## Task 1.4 - Config & Secrets Management {#task-14}

**What this verifies:** Config validators, startup secret audit, and environment coercion rules are enforced and test-covered.

**Prerequisites:**
- Task 1.3 complete
- `.env` file present
- Virtual environment activated

---

### Step 1 - Start server with valid .env

```powershell
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

> ✅ Expected: Startup succeeds with no "Secret validation failed" errors.
> ⚠️ If startup fails, read the emitted secret key names and fix `.env` accordingly.

---

### Step 2 - Confirm healthy startup contract

```powershell
curl http://127.0.0.1:8000/health
```

> ✅ Expected: `200 OK` and the standard health JSON payload.

---

### Step 3 - Deliberately blank OPENROUTER_API_KEY

```powershell
(Get-Content .env) -replace '^OPENROUTER_API_KEY=.*$', 'OPENROUTER_API_KEY=' | Set-Content .env
```

> ✅ Expected: `.env` now contains an empty `OPENROUTER_API_KEY` value.

```powershell
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

> ✅ Expected: Startup aborts with `RuntimeError: ARIA cannot start: missing or invalid secrets. See logs above.`
> ⚠️ If it still starts, ensure `.env` saved correctly and restart uvicorn process.

---

### Step 4 - Test LOG_LEVEL coercion from lowercase

```powershell
(Get-Content .env) -replace '^OPENROUTER_API_KEY=.*$', 'OPENROUTER_API_KEY=test-key' -replace '^LOG_LEVEL=.*$', 'LOG_LEVEL=debug' | Set-Content .env
```

> ✅ Expected: `.env` now has `LOG_LEVEL=debug` and a non-empty API key.

```powershell
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

> ✅ Expected: Startup succeeds because `debug` is coerced to `DEBUG` by config validation.

---

### Step 5 - Run config test suite

```powershell
pytest tests/test_config.py -v
```

> ✅ Expected: all config and secrets tests pass, including validator, coercion, singleton cache, and audit behavior checks.
> ⚠️ If tests fail, run `pytest -k config -vv` to inspect which validator expectation failed.

---

### ✅ Task 1.4 Complete

Config is hardened for production safety. You are ready for **Phase 2** implementation work.

---

## Task 2.1 - File Upload Endpoint {#task-21}

**What this verifies:** File and URL ingestion entrypoints accept valid inputs, reject invalid ones, persist uploads to local storage, and return trackable `doc_id` values.

**Prerequisites:**
- Task 1.4 complete
- Virtual environment activated
- `.env` contains valid required runtime values

---

### Step 1 - Install upload dependency

```powershell
pip install aiofiles
```

> ✅ Expected: `Successfully installed aiofiles-...` appears.
> ⚠️ If installation fails, verify pip is running inside `(.venv)`.

---

### Step 2 - Start ARIA API

```powershell
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

> ✅ Expected: Server starts successfully with no startup errors.
> ⚠️ If startup fails with secret validation errors, fix missing keys in `.env` first.

---

### Step 3 - Upload a PDF through Swagger UI

```powershell
start http://127.0.0.1:8000/docs
```

> ✅ Expected: Swagger UI opens. Expand `POST /api/v1/ingest/upload`, attach a `.pdf` file, then execute and receive `200` with `doc_id`, `doc_type`, and `status`.
> ⚠️ If you see 422, ensure field name is exactly `file` and request is `multipart/form-data`.

---

### Step 4 - Upload a file via curl form data

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/ingest/upload" --form "file=@C:\Users\mehta\Desktop\GenAIProject\aria\tests\sample.txt" --form "metadata={\"source\":\"manual\"}"
```

> ✅ Expected response `200 OK`:
> ```json
> {
>   "doc_id": "<uuid>",
>   "filename": "sample.txt",
>   "doc_type": "txt",
>   "status": "pending",
>   "message": "File uploaded and registered successfully"
> }
> ```
> ⚠️ If upload fails with content-type issues, ensure `--form` is used (not raw JSON body).

---

### Step 5 - Test URL ingestion endpoint

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/ingest/upload-url" -H "Content-Type: application/json" -d "{\"url\":\"https://example.com/article\",\"metadata\":{\"source\":\"crawler\"}}"
```

> ✅ Expected response `200 OK` with `doc_type` = `url` and `status` = `pending`.
> ⚠️ If scheme is not `http` or `https`, endpoint returns `400`.

---

### Step 6 - Verify uploaded file was saved on disk

```powershell
dir .\storage\uploads -Recurse
```

> ✅ Expected: A subfolder named with generated `doc_id` exists, containing the uploaded file.
> ⚠️ If folder is missing, check write permissions for `LOCAL_STORAGE_PATH` and server logs for save failures.

---

### Step 7 - Run ingestion endpoint test suite

```powershell
pytest tests/test_ingest_upload.py -v
```

> ✅ Expected: Upload and URL ingestion tests pass, including extension validation, size limit handling, and file persistence checks.
> ⚠️ If async tests are skipped, ensure `pytest-asyncio` is installed in the active environment.

---

### ✅ Task 2.1 Complete

Ingestion entrypoints are now live. Proceed to **Task 2.2 - Document Parsing Pipeline**.

---

## Task 2.2 - Text Extraction & Chunking {#task-22}

**What this verifies:** Uploaded documents and URLs can be extracted into raw text, split into overlap-aware chunks, and tracked through ingestion status for downstream embedding.

**Prerequisites:**
- Task 2.1 complete
- Virtual environment activated
- API server running locally

---

### Step 1 - Install extraction and crawling dependencies

```powershell
pip install pymupdf python-docx crawl4ai
```

> ✅ Expected: Packages install successfully.
> ⚠️ On first `crawl4ai` usage, browser/runtime assets may download and take extra time.

---

### Step 2 - Start ARIA API server

```powershell
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

> ✅ Expected: Server starts without import/runtime errors.
> ⚠️ If PyMuPDF import fails, ensure code imports `fitz` (module alias for PyMuPDF).

---

### Step 3 - Upload a PDF from Swagger

```powershell
start http://127.0.0.1:8000/docs
```

> ✅ Expected: In `POST /api/v1/ingest/upload`, uploading a `.pdf` returns `200` with a generated `doc_id`.

---

### Step 4 - Trigger processing for the uploaded document

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/ingest/process/<doc_id>"
```

> ✅ Expected response:
> ```json
> {
>   "doc_id": "<doc_id>",
>   "status": "processing",
>   "message": "Extraction started"
> }
> ```

---

### Step 5 - Poll document status endpoint

```powershell
curl http://127.0.0.1:8000/api/v1/ingest/status/<doc_id>
```

> ✅ Expected: Returns full `DocumentRecord` JSON with `status` transitioning to `processing`.

---

### Step 6 - Inspect extraction/chunking logs

```powershell
# Observe the uvicorn terminal output while processing runs
```

> ✅ Expected: Logs include `doc_id`, `total_chunks`, `avg_chunk_size_chars`, and `chunking_ms`.
> ⚠️ DOCX table content may vary based on merged-cell layouts; verify extracted rows visually for edge-case documents.

---

### Step 7 - Run extraction and chunker tests

```powershell
pytest tests/test_extraction.py tests/test_chunker.py -v
```

> ✅ Expected: Tests pass for PDF/DOCX/TXT extraction, URL extraction mock path, encrypted PDF failure case, and chunking behavior checks.
> ⚠️ If tests fail due permissions, verify the process can write/read temporary files and storage paths.

---

### ✅ Task 2.2 Complete

Text extraction and chunk generation are ready. Proceed to **Task 2.3 - Embedding & Vector Upsert**.

---

## Task 2.3 - Embedding Generation & Vector Storage {#task-23}

**What this verifies:** Chunk embeddings are generated in batches, vectors are upserted into Qdrant, and the ingestion pipeline completes end-to-end to `completed` status.

**Prerequisites:**
- Task 2.2 complete
- Qdrant container running (`docker-compose up -d`)
- `.venv` exists in project root

---

### Step 1 - Verify guard fails outside .venv

```powershell
deactivate
pytest tests/test_embedder.py -q
```

> ✅ Expected: pytest exits immediately with `❌ Tests must be run inside the project .venv`.
> ⚠️ This is intentional from `tests/conftest.py`.

---

### Step 2 - Activate .venv and verify Python path

```powershell
.\.venv\Scripts\Activate.ps1
python -V
where.exe python
```

> ✅ Expected: first Python path resolves under `aria\.venv\Scripts\python.exe`.

---

### Step 3 - Run full pipeline from Swagger

```powershell
start http://127.0.0.1:8000/docs
```

> ✅ Expected: Upload a PDF via `POST /api/v1/ingest/upload`, copy returned `doc_id`, call `POST /api/v1/ingest/process/{doc_id}`.

---

### Step 4 - Poll status until completed

```powershell
curl http://127.0.0.1:8000/api/v1/ingest/status/<doc_id>
```

> ✅ Expected: status transitions to `completed` when embedding+upsert finishes.

---

### Step 5 - Confirm vectors in Qdrant dashboard

```powershell
start http://localhost:6333/dashboard
```

> ✅ Expected: `aria_documents` collection vector count increases for processed document chunks.
> ⚠️ Qdrant must be reachable for vector store tests and pipeline upserts.

---

### Step 6 - Run Task 2.3 test suites

```powershell
pytest tests/test_embedder.py tests/test_vector_store.py -v
```

> ✅ Expected: embedder/vector-store tests pass.
> ⚠️ First HuggingFace embedding call may download model artifacts if not cached yet.

---

### ✅ Task 2.3 Complete

Embedding and vector storage are complete. Proceed to **Phase 3 semantic retrieval and RAG search**.

---

## Task 2.4 - Entity & Relationship Extraction {#task-24}

**What this verifies:** The ingestion pipeline now performs LLM-based graph extraction per chunk and persists a linked knowledge graph in Neo4j alongside Qdrant vectors.

**Prerequisites:**
- Task 2.3 complete
- Virtual environment activated
- Qdrant container running
- Neo4j Aura credentials configured in `.env` (`NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`)

---

### Step 1 - Activate .venv and run API

```powershell
cd C:\Users\mehta\Desktop\GenAIProject\aria
.\.venv\Scripts\Activate.ps1
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

> ✅ Expected: API starts successfully and `/health` reports `qdrant` and `neo4j` as reachable.

---

### Step 2 - Upload a real document in Swagger

```powershell
start http://127.0.0.1:8000/docs
```

> ✅ Expected: `POST /api/v1/ingest/upload` returns `200` with a generated `doc_id`.

---

### Step 3 - Start processing for that doc

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/ingest/process/<doc_id>"
```

> ✅ Expected response shape (background task started):
> ```json
> {
>   "doc_id": "<doc_id>",
>   "total_chunks": 0,
>   "total_upserted": 0,
>   "entities_upserted": 0,
>   "relations_upserted": 0,
>   "status": "processing",
>   "duration_ms": 0
> }
> ```

---

### Step 4 - Poll status for final PipelineResult

```powershell
curl http://127.0.0.1:8000/api/v1/ingest/status/<doc_id>
```

> ✅ Expected: `status` becomes `completed` and response `metadata.pipeline_result` contains non-zero `entities_upserted` and `relations_upserted` for graph-rich documents.

---

### Step 5 - Verify graph data in Neo4j Aura Console

Run these exact queries in the Neo4j Query tab:

```cypher
// Count all nodes by label
MATCH (n) RETURN labels(n) AS label, count(n) AS count

// See all entities extracted from a document
MATCH (d:Document)-[:MENTIONS]->(e:Entity)
WHERE d.doc_id = "<your_doc_id>"
RETURN e.name, e.entity_type, e.description

// See all relationships between entities
MATCH (s:Entity)-[r:RELATES_TO]->(t:Entity)
RETURN s.name, r.type, t.name, r.context
LIMIT 20
```

> ✅ Expected: `Document` node exists for your `doc_id`, linked `Entity` nodes exist, and `RELATES_TO` edges include relation type and context.

---

### Step 6 - Run graph extractor unit tests (mocked LLM)

```powershell
pytest tests/test_graph_extractor.py -v
```

> ✅ Expected: all graph extractor unit tests pass, including malformed JSON fallback and semaphore concurrency limit checks.

---

### Step 7 - Run Neo4j integration tests only

```powershell
pytest tests/test_neo4j_store.py -m integration -v
```

> ✅ Expected: tests pass when Neo4j credentials are available.
> ✅ Expected (without `NEO4J_URI`): tests are skipped automatically to keep CI fast.

---

### ⚠️ Notes

- OpenRouter rate limits may hit the extractor semaphore; reduce concurrent extraction from `5` to `3` if you receive repeated 429 errors.
- LLM malformed JSON on some chunks is expected; pipeline continues and persists valid chunks.
- Neo4j Aura free tier can drop connections intermittently; retry the run since retry logic is not implemented yet.

---

### ✅ Task 2.4 Complete

Entity and relationship extraction is now integrated into ingestion, and Neo4j graph persistence is validated with both unit and integration coverage.

---

## Task 2.5 - Ingestion Status & Listing Endpoints {#task-25}

**What this verifies:** Status, list, and summary endpoints now provide a full document lifecycle view with pagination, filtering, and aggregate metrics.

**Prerequisites:**
- Task 2.4 complete
- Virtual environment activated (`.venv`)
- API running locally on `http://127.0.0.1:8000`
- Swagger UI available

---

### Step 1 - Start API and open Swagger

```powershell
cd C:\Users\mehta\Desktop\GenAIProject\aria
.\.venv\Scripts\Activate.ps1
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

> ✅ Expected: Server starts with no import/config errors.

```powershell
start http://127.0.0.1:8000/docs
```

> ✅ Expected: Swagger opens successfully.

---

### Step 2 - Upload 2-3 different documents

Use Swagger `POST /api/v1/ingest/upload` for PDF and TXT, and `POST /api/v1/ingest/upload-url` for URL.

> ✅ Expected upload response shape:
> ```json
> {
>   "doc_id": "<uuid>",
>   "filename": "<original name or URL>",
>   "doc_type": "pdf|txt|url",
>   "status": "pending",
>   "message": "..."
> }
> ```

---

### Step 3 - Trigger processing for each returned doc_id

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/ingest/process/<doc_id_1>"
curl -X POST "http://127.0.0.1:8000/api/v1/ingest/process/<doc_id_2>"
curl -X POST "http://127.0.0.1:8000/api/v1/ingest/process/<doc_id_3>"
```

> ✅ Expected: each call returns `200` and starts background processing.

---

### Step 4 - Poll each status endpoint until queryable

```powershell
curl "http://127.0.0.1:8000/api/v1/ingest/status/<doc_id_1>"
curl "http://127.0.0.1:8000/api/v1/ingest/status/<doc_id_2>"
curl "http://127.0.0.1:8000/api/v1/ingest/status/<doc_id_3>"
```

> ✅ Expected status response shape:
> ```json
> {
>   "doc_id": "<uuid>",
>   "filename": "<string>",
>   "doc_type": "pdf|docx|txt|url",
>   "status": "pending|processing|completed|failed",
>   "source_url": "<string|null>",
>   "size_bytes": 1234,
>   "created_at": "2026-03-14T16:40:00.000000+00:00",
>   "updated_at": "2026-03-14T16:41:02.000000+00:00",
>   "error": null,
>   "total_chunks": 6,
>   "total_vectors": 6,
>   "entities_upserted": 8,
>   "relations_upserted": 5,
>   "pipeline_ms": 9539,
>   "age_seconds": 62,
>   "is_queryable": true
> }
> ```
> ✅ For completed documents: `is_queryable` must be `true`.

---

### Step 5 - Verify listing endpoint with pagination

```powershell
curl "http://127.0.0.1:8000/api/v1/ingest/?page=1&page_size=2"
```

> ✅ Expected list response shape:
> ```json
> {
>   "documents": [
>     {
>       "doc_id": "<uuid>",
>       "status": "completed",
>       "is_queryable": true
>     }
>   ],
>   "total": 3,
>   "page": 1,
>   "page_size": 2,
>   "total_pages": 2
> }
> ```

---

### Step 6 - Verify list filtering by completed status

```powershell
curl "http://127.0.0.1:8000/api/v1/ingest/?status=completed&page=1&page_size=10"
```

> ✅ Expected: only documents with `"status": "completed"` are returned.

---

### Step 7 - Verify summary aggregates

```powershell
curl "http://127.0.0.1:8000/api/v1/ingest/summary"
```

> ✅ Expected summary response shape:
> ```json
> {
>   "total_documents": 3,
>   "by_status": {
>     "completed": 2,
>     "failed": 1
>   },
>   "by_type": {
>     "pdf": 1,
>     "txt": 1,
>     "url": 1
>   },
>   "total_chunks": 10,
>   "total_vectors": 10,
>   "total_entities": 12,
>   "total_relations": 7,
>   "storage_bytes": 245760
> }
> ```

---

### Step 8 - Run Task 2.5 tests

```powershell
pytest tests/test_ingest_status.py -v
```

> ✅ Expected: all Task 2.5 status/list/summary tests pass.

---

### ⚠️ Notes

- Route ordering matters: if a dynamic path like `/{doc_id}` is registered before `/summary`, requests to `/summary` may be incorrectly matched as a `doc_id`.
- `page_size > 50` returns `400` by design to prevent expensive list calls.
- `age_seconds` depends on UTC clock handling; mixed naive/aware datetimes can produce incorrect ages if timezone normalization is missing.

---

### ✅ Task 2.5 Complete

The ingestion registry is now a full document management surface with detailed status views, paginated/filterable listing, and system-wide ingestion summaries.

---

## Task 3.1 - Semantic Search Module {#task-31}

**What this verifies:** Query embeddings are generated, top-K semantic retrieval is executed against Qdrant, and results return with ranked scores and source metadata.

**Prerequisites:**
- Task 2.5 complete
- Qdrant container running (`docker-compose up -d`)
- Virtual environment activated (`.venv`)
- At least one ingested document with `status = completed`

---

### Step 1 - Ensure API is running

```powershell
cd C:\Users\mehta\Desktop\GenAIProject\aria
.\.venv\Scripts\Activate.ps1
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

> ✅ Expected: API starts cleanly and `/health` returns `200`.

---

### Step 2 - Ensure at least one COMPLETED document exists

```powershell
curl "http://127.0.0.1:8000/api/v1/ingest/?status=completed&page=1&page_size=10"
```

> ✅ Expected: response `documents` includes at least one item.
> ⚠️ If empty, upload and process a document first via `/api/v1/ingest/upload` + `/api/v1/ingest/process/{doc_id}`.

---

### Step 3 - Call semantic search endpoint from Swagger or curl

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/semantic" -H "Content-Type: application/json" -d "{\"query\":\"summarize key findings from the uploaded report\",\"top_k\":5,\"score_threshold\":0.0,\"filters\":{}}"
```

> ✅ Expected `SemanticSearchResponse` shape:
> ```json
> {
>   "query": "summarize key findings from the uploaded report",
>   "results": [
>     {
>       "chunk_id": "<chunk-id>",
>       "doc_id": "<doc-id>",
>       "text": "<chunk text>",
>       "score": 0.87,
>       "chunk_index": 2,
>       "char_start": 620,
>       "char_end": 980,
>       "filename": "report.pdf",
>       "doc_type": "pdf",
>       "source_url": null,
>       "page_count": 8,
>       "metadata": {}
>     }
>   ],
>   "total_returned": 5,
>   "search_ms": 45,
>   "model_used": "all-MiniLM-L6-v2"
> }
> ```

---

### Step 4 - Verify results are sorted by score descending

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/semantic" -H "Content-Type: application/json" -d "{\"query\":\"report highlights\",\"top_k\":5,\"score_threshold\":0.0,\"filters\":{}}"
```

> ✅ Expected: `results[0].score >= results[1].score >= ...`.

---

### Step 5 - Validate score_threshold filtering

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/semantic" -H "Content-Type: application/json" -d "{\"query\":\"report highlights\",\"top_k\":10,\"score_threshold\":0.99,\"filters\":{}}"
```

> ✅ Expected: fewer results than the same query with `score_threshold = 0.0`.

---

### Step 6 - Validate scoped document search

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/semantic/<doc_id>?query=report%20highlights&top_k=5"
```

> ✅ Expected: all returned chunks belong to `<doc_id>`.

---

### Step 7 - Run unit tests (no live Qdrant dependency)

```powershell
pytest tests/test_semantic_search.py -k "not integration" -v
```

> ✅ Expected: unit tests pass for request validation, convenience wrapper parity, and unqueryable-doc route handling.

---

### Step 8 - Run integration tests (live Qdrant)

```powershell
pytest tests/test_semantic_search.py -k "integration" -v
```

> ✅ Expected: integration tests pass when Qdrant is reachable.
> ✅ Expected: integration tests are skipped if Qdrant is unavailable.

---

### ⚠️ Notes

- Very high `score_threshold` values can produce empty result sets even when relevant chunks exist.
- Running semantic search before any documents are ingested (or before they complete processing) can return no results or validation errors.
- If Qdrant is not running on Docker, semantic search and integration tests will fail or skip due to backend unavailability.

---

### ✅ Task 3.1 Complete

Semantic search is now live with ranked chunk retrieval and metadata-rich responses, enabling the next hybrid retrieval and reranking phases.

---

## Task 3.2 - Hybrid Search {#task-32}

**What this verifies:** Hybrid retrieval combines semantic similarity and BM25 keyword matching with RRF fusion, improving recall for exact-term queries.

**Prerequisites:**
- Task 3.1 complete
- Qdrant running via Docker
- Virtual environment activated (`.venv`)
- At least one document processed to `completed`

---

### Step 1 - Start API and confirm completed corpus

```powershell
cd C:\Users\mehta\Desktop\GenAIProject\aria
.\.venv\Scripts\Activate.ps1
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

> ✅ Expected: API starts successfully.

```powershell
curl "http://127.0.0.1:8000/api/v1/ingest/?status=completed&page=1&page_size=10"
```

> ✅ Expected: at least one completed document exists.
> ⚠️ If none exist, upload and process a document before continuing.

---

### Step 2 - Compare semantic and hybrid side-by-side

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/semantic" -H "Content-Type: application/json" -d "{\"query\":\"project experience with blockchain\",\"top_k\":5,\"score_threshold\":0.0,\"filters\":{}}"
```

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/hybrid" -H "Content-Type: application/json" -d "{\"query\":\"project experience with blockchain\",\"top_k\":5,\"score_threshold\":0.0,\"filters\":{},\"semantic_weight\":0.7,\"bm25_weight\":0.3,\"rrf_k\":60}"
```

> ✅ Expected: both endpoints return ranked chunk lists; hybrid may include keyword-specific hits not seen in semantic-only output.

---

### Step 3 - Keyword-specific query to surface BM25 precision

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/hybrid" -H "Content-Type: application/json" -d "{\"query\":\"<exact_rare_term_from_doc>\",\"top_k\":5,\"score_threshold\":0.0,\"filters\":{},\"semantic_weight\":0.7,\"bm25_weight\":0.3,\"rrf_k\":60}"
```

> ✅ Expected: BM25-driven chunk(s) containing the exact term appear in hybrid results even when semantic retrieval is weaker.

---

### Step 4 - Adjust weights and observe fused ranking shifts

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/hybrid" -H "Content-Type: application/json" -d "{\"query\":\"project experience with blockchain\",\"top_k\":5,\"score_threshold\":0.0,\"filters\":{},\"semantic_weight\":0.9,\"bm25_weight\":0.1,\"rrf_k\":60}"
```

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/hybrid" -H "Content-Type: application/json" -d "{\"query\":\"project experience with blockchain\",\"top_k\":5,\"score_threshold\":0.0,\"filters\":{},\"semantic_weight\":0.5,\"bm25_weight\":0.5,\"rrf_k\":60}"
```

> ✅ Expected: rank ordering and blended scores change as semantic/BM25 weights shift.

---

### Step 5 - Run Task 3.2 test suite

```powershell
pytest tests/test_hybrid_search.py -v
```

> ✅ Expected: all hybrid search tests pass.

---

### ⚠️ Notes

- BM25 index is in-memory only. Restarting uvicorn clears it; re-run `/api/v1/ingest/process/{doc_id}` to repopulate.
- If no chunks were indexed yet, `/query/hybrid` can return empty results even with valid requests.
- Keep `semantic_weight + bm25_weight == 1.0`; invalid combinations return validation errors.

---

### ✅ Task 3.2 Complete

Hybrid search is operational with RRF fusion and configurable weighting between semantic recall and keyword precision.

---

## Task 3.3 - Reranking & Context Window Packing {#task-33}

**What this verifies:** Retrieval candidates are reranked, packed into a bounded context window, and returned with citation-marked context ready for grounded answer generation.

**Prerequisites:**
- Task 3.2 complete
- Qdrant running and reachable
- Virtual environment activated (`.venv`)
- At least one document processed to `completed`

---

### Step 1 - Compare semantic, hybrid, and rerank on the same query

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/semantic" -H "Content-Type: application/json" -d "{\"query\":\"postgresql\",\"top_k\":6,\"score_threshold\":0.0,\"filters\":{}}"
```

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/hybrid" -H "Content-Type: application/json" -d "{\"query\":\"postgresql\",\"top_k\":6,\"score_threshold\":0.0,\"filters\":{},\"semantic_weight\":0.7,\"bm25_weight\":0.3,\"rrf_k\":60}"
```

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/rerank" -H "Content-Type: application/json" -d "{\"query\":\"postgresql\",\"top_k\":6,\"score_threshold\":0.0,\"filters\":{},\"semantic_weight\":0.7,\"bm25_weight\":0.3,\"rrf_k\":60,\"rerank_top_n\":5,\"max_context_chars\":6000,\"use_hybrid\":true}"
```

> ✅ Expected: semantic returns broad vector matches, hybrid returns fused candidates, and rerank narrows/scales candidates with updated scores and packed context.

---

### Step 2 - Keyword-heavy query check

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/hybrid" -H "Content-Type: application/json" -d "{\"query\":\"<exact_rare_term_from_document>\",\"top_k\":8,\"score_threshold\":0.0,\"filters\":{},\"semantic_weight\":0.7,\"bm25_weight\":0.3,\"rrf_k\":60}"
```

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/rerank" -H "Content-Type: application/json" -d "{\"query\":\"<exact_rare_term_from_document>\",\"top_k\":8,\"score_threshold\":0.0,\"filters\":{},\"semantic_weight\":0.7,\"bm25_weight\":0.3,\"rrf_k\":60,\"rerank_top_n\":5,\"max_context_chars\":6000,\"use_hybrid\":true}"
```

> ✅ Expected: hybrid surfaces lexical BM25 candidates and rerank reprioritizes the final list.

---

### Step 3 - Toggle passthrough reranker backend

Update `.env`:

```powershell
(Get-Content .env) -replace '^RERANKER_BACKEND=.*$', 'RERANKER_BACKEND=none' | Set-Content .env
```

Restart API:

```powershell
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

Run rerank endpoint again:

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/rerank" -H "Content-Type: application/json" -d "{\"query\":\"postgresql\",\"top_k\":6,\"score_threshold\":0.0,\"filters\":{},\"semantic_weight\":0.7,\"bm25_weight\":0.3,\"rrf_k\":60,\"rerank_top_n\":5,\"max_context_chars\":6000,\"use_hybrid\":true}"
```

> ✅ Expected: `backend_used` is `none`, and chunk ordering follows retrieval order with top-N trimming only.

---

### Step 4 - Inspect packed context payload

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/query/rerank" -H "Content-Type: application/json" -d "{\"query\":\"postgresql\",\"top_k\":6,\"score_threshold\":0.0,\"filters\":{},\"semantic_weight\":0.7,\"bm25_weight\":0.3,\"rrf_k\":60,\"rerank_top_n\":5,\"max_context_chars\":6000,\"use_hybrid\":true}" | ConvertTo-Json -Depth 8
```

> ✅ Expected: `packed_context.context_str` contains citation markers like `[1]`, source lines, and joined context blocks.

---

### Step 5 - Run Task 3.3 tests

```powershell
pytest tests/test_reranker.py tests/test_context_packer.py -v
```

> ✅ Expected: all reranker and context packer tests pass.

---

### ⚠️ Notes

- LOCAL cross-encoder downloads about 80MB on first run; expect startup delay for first rerank request.
- Rerank endpoint fetches `top_k * 3` candidates for headroom before reranking, so it is slower than semantic-only retrieval by design.

---

### ✅ Task 3.3 Complete

Reranking and context window packing are now integrated into retrieval flow and produce citation-ready context for grounded generation.

---

## Task 3.3A - Cohere Reranking Validation in Swagger {#task-33a}

**What this verifies:** The `/api/v1/query/rerank` endpoint is using Cohere as the reranking backend and returning packed, citation-ready context from Swagger UI.

**Prerequisites:**
- Task 3.3 complete
- `RERANKER_BACKEND=cohere` in `.env`
- `COHERE_API_KEY` set in `.env`
- Qdrant reachable and at least one document in `completed` state
- Virtual environment activated (`.venv`)

---

### Step 1 - Restart API to apply `.env` reranker settings

```powershell
cd C:\Users\mehta\Desktop\GenAIProject\aria
.\.venv\Scripts\Activate.ps1
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

> ✅ Expected: API starts successfully with no config/runtime errors.
> ⚠️ If startup fails, verify `RERANKER_BACKEND` and `COHERE_API_KEY` are present and non-empty.

---

### Step 2 - Open Swagger UI

```powershell
start http://127.0.0.1:8000/docs
```

> ✅ Expected: Swagger page loads and includes `POST /api/v1/query/rerank`.

---

### Step 3 - Confirm a queryable document exists

In Swagger, run `GET /api/v1/ingest/` with:
- `status = completed`
- `page = 1`
- `page_size = 10`

> ✅ Expected: At least one completed document appears.
> ⚠️ If no completed docs exist, upload/process a document first from ingest endpoints.

---

### Step 4 - Execute rerank request from Swagger

In Swagger, open `POST /api/v1/query/rerank`, click **Try it out**, and use this body:

```json
{
	"query": "postgresql production readiness and migration",
	"top_k": 6,
	"score_threshold": 0.0,
	"filters": {},
	"semantic_weight": 0.7,
	"bm25_weight": 0.3,
	"rrf_k": 60,
	"rerank_top_n": 5,
	"max_context_chars": 6000,
	"use_hybrid": true
}
```

> ✅ Expected:
> - HTTP `200`
> - Response includes `backend_used` set to `cohere`
> - `reranked_chunks` is sorted by reranked relevance
> - `packed_context.context_str` contains citation markers like `[1]`, `[2]`

---

### Step 5 - Validate fallback behavior with hybrid toggle

Run the same request again in Swagger with:
- `use_hybrid = false`

> ✅ Expected: Request still succeeds, but candidates are sourced from semantic retrieval only before Cohere reranking.
> ✅ Expected: `backend_used` remains `cohere`.

---

### Step 6 - Validate threshold trimming

Run the request with a stricter threshold:
- `score_threshold = 0.5`

> ✅ Expected: `total_returned` is equal to or lower than the previous run.
> ✅ Expected: `reranked_chunks` and `packed_context.sources` reflect the trimmed set.

---

### Step 7 - Negative test for missing/invalid Cohere key

Temporarily set an invalid key in `.env`, restart API, and run `POST /api/v1/query/rerank` again from Swagger.

> ✅ Expected: endpoint returns `503` with `Rerank backend unavailable: ...`.
> ✅ Expected: no server crash; error is handled cleanly by API layer.

After test, restore valid `COHERE_API_KEY` and restart API.

---

### ✅ Task 3.3A Complete

Cohere-backed reranking is now verified through Swagger, including normal flow, semantic-only candidate mode, threshold behavior, and backend-error handling.

---

## Task 3.4 - /query/rag Endpoint {#task-34}

**What this verifies:** A single `POST /api/v1/query/rag` request now executes retrieval, reranking, context packing, and grounded answer generation with citation-aware output.

**Prerequisites:**
- Task 3.3 complete
- Qdrant running and reachable
- OpenRouter key configured in `.env`
- Virtual environment activated (`.venv`)
- At least one document in `completed` status

---

### Step 1 - Start API and open Swagger

```powershell
cd C:\Users\mehta\Desktop\GenAIProject\aria
.\.venv\Scripts\Activate.ps1
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

> ✅ Expected: API starts successfully.

```powershell
start http://127.0.0.1:8000/docs
```

> ✅ Expected: Swagger opens and shows `POST /api/v1/query/rag`.

---

### Step 2 - Ingest and process one document

Use Swagger `POST /api/v1/ingest/upload` to upload a small TXT/PDF, then call `POST /api/v1/ingest/process/{doc_id}`.

Poll with `GET /api/v1/ingest/status/{doc_id}` until `status = completed`.

> ✅ Expected: document becomes queryable (`is_queryable = true`).

---

### Step 3 - Call `/query/rag` with a document-grounded question

In Swagger `POST /api/v1/query/rag`, use:

```json
{
	"query": "What does this document say about PostgreSQL migration?",
	"top_k": 10,
	"top_n_rerank": 5,
	"score_threshold": 0.0,
	"filters": {},
	"use_hybrid": true,
	"semantic_weight": 0.7,
	"bm25_weight": 0.3,
	"max_context_chars": 12000,
	"include_reasoning": false,
	"include_sources": true
}
```

> ✅ Expected `RAGResponse` shape:

```json
{
	"query": "What does this document say about PostgreSQL migration?",
	"answer": "...grounded answer with inline citations [1]...",
	"reasoning": null,
	"sources": [
		{
			"citation_index": 1,
			"chunk_id": "<chunk-id>",
			"doc_id": "<doc-id>",
			"filename": "<filename>",
			"source_url": null,
			"char_start": 0,
			"char_end": 400,
			"score": 0.91
		}
	],
	"citation_map": {
		"1": {
			"chunk_id": "<chunk-id>",
			"doc_id": "<doc-id>",
			"text": "<chunk text>",
			"score": 0.91,
			"chunk_index": 0,
			"char_start": 0,
			"char_end": 400,
			"filename": "<filename>",
			"doc_type": "txt",
			"source_url": null,
			"page_count": null,
			"metadata": {}
		}
	},
	"strategy": "hybrid",
	"retrieval_ms": 42,
	"rerank_ms": 18,
	"generate_ms": 350,
	"total_ms": 410,
	"llm_model": "openrouter/<model>",
	"embedding_model": "all-MiniLM-L6-v2",
	"chunks_retrieved": 12,
	"chunks_after_rerank": 5,
	"chunks_in_context": 5
}
```

---

### Step 4 - Validate reasoning output

Run `POST /api/v1/query/rag` with `include_reasoning = true`.

> ✅ Expected: `reasoning` is populated as a non-null string when the provider returns reasoning details.

---

### Step 5 - Validate no source block in answer

Run `POST /api/v1/query/rag` with `include_sources = false`.

> ✅ Expected: `sources` is `[]` and `citation_map` is `{}`.
> ✅ Expected: answer does not include the appended `Sources:` block.

---

### Step 6 - Compare hybrid vs semantic strategy

Run two requests with the same query:
- Request A: `use_hybrid = true`
- Request B: `use_hybrid = false`

> ✅ Expected: response `strategy` is `hybrid` for A and `semantic` for B.
> ✅ Expected: both calls return valid non-empty `answer` values.

---

### Step 7 - Ask an unanswerable question

Ask a question unrelated to document content (for example, an external fact not present in the uploaded text).

> ✅ Expected: ARIA explicitly states the context does not contain enough information and does not hallucinate unsupported facts.

---

### Step 8 - Run unit tests

```powershell
pytest tests/test_rag_endpoint.py -v
```

> ✅ Expected: unit tests pass for response shape, source toggles, validation, and timing/citation checks.

---

### Step 9 - Run integration tests

```powershell
pytest tests/test_rag_endpoint.py -v -m integration
```

> ✅ Expected: end-to-end RAG tests pass when Qdrant and OpenRouter are reachable.

---

### ⚠️ Notes

- OpenRouter free tier has RPM limits; if `/query/rag` times out or fails intermittently, retry after 10 seconds.
- If answer says context is insufficient when you expect a direct answer, lower `score_threshold` or raise `top_k` to widen retrieval recall.

---

### ✅ Task 3.4 Complete

The `/query/rag` endpoint now returns grounded natural-language answers from a single call, including strategy/timing visibility and citation-aware source data.

---

## Task 4.1 - Graph Query Module {#task-41}

**What this verifies:** The graph query layer is live with typed entity lookup, multi-hop traversal, shortest-path search, entity discovery, and stats endpoints backed by Neo4j.

**Prerequisites:**
- At least one document fully ingested with graph extraction completed (entities + relations persisted in Neo4j)
- API running locally (`uvicorn main:app --host 0.0.0.0 --port 8000 --reload`)
- Swagger UI available at `http://127.0.0.1:8000/docs`

---

### Step 1 - Confirm graph data exists

```powershell
curl "http://127.0.0.1:8000/api/v1/graph/stats"
```

> ✅ Expected:
> ```json
> {
>   "entity_count": 12,
>   "doc_count": 3,
>   "relation_count": 18
> }
> ```
> ⚠️ If all counts are zero, ingest/process at least one document first.

---

### Step 2 - Find a real entity name in Neo4j

Run in Neo4j Aura Query tab:

```cypher
// Confirm entities available to query
MATCH (e:Entity) RETURN e.name, e.entity_type LIMIT 10
```

> ✅ Expected: returns at least one entity name you can query via API.

---

### Step 3 - Lookup one entity

Use URL-encoded entity name in Swagger or curl:

```powershell
curl "http://127.0.0.1:8000/api/v1/graph/entity/OpenAI%20Company"
```

> ✅ Expected: `EntityLookupResult` with `entity`, `direct_relations`, `mentioned_in`, and `total_relations`.

---

### Step 4 - Run one-hop traversal

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/graph/search" -H "Content-Type: application/json" -d "{\"entity_name\":\"OpenAI Company\",\"hop_depth\":1,\"limit\":50}"
```

> ✅ Expected: `GraphSearchResponse` with `result.hop_depth = 1`, `total_paths >= 0`, and non-empty `cypher_used`.

---

### Step 5 - Run two-hop traversal and compare

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/graph/search" -H "Content-Type: application/json" -d "{\"entity_name\":\"OpenAI Company\",\"hop_depth\":2,\"limit\":50}"
```

> ✅ Expected: 2-hop response returns path coverage greater than or equal to 1-hop for the same seed entity.

Verify traversal in Neo4j:

```cypher
// Verify traversal matches API response
MATCH (e:Entity {name: "YourEntity"})-[r:RELATES_TO*1..2]-(other)
RETURN e.name, r, other.name LIMIT 20
```

---

### Step 6 - Query shortest connection

```powershell
curl "http://127.0.0.1:8000/api/v1/graph/connection?source=OpenAI%20Company&target=Sam%20Altman&max_hops=3"
```

> ✅ Expected: `GraphPath` response with `nodes`, `edges`, and `path_length`.
> ✅ If no connection exists within `max_hops`, endpoint returns `404` with `No path found`.

---

### Step 7 - Search entities by partial name

```powershell
curl "http://127.0.0.1:8000/api/v1/graph/entities?search=open&limit=20"
```

> ✅ Expected: `list[EntityNode]` filtered by case-insensitive partial match.

---

### Step 8 - (Optional) Filter entities by type

```powershell
curl "http://127.0.0.1:8000/api/v1/graph/entities?entity_type=ORGANIZATION&limit=20"
```

> ✅ Expected: typed entity list sorted by mention volume.

---

### Step 9 - Run Task 4.1 test suite

```powershell
pytest tests/test_graph_query.py -v
pytest tests/test_graph_query.py -v -m integration
```

> ✅ Expected: unit tests pass.
> ✅ Expected: integration tests pass when a real Neo4j Aura instance is reachable; otherwise they may skip.

---

### ⚠️ Notes

- Neo4j Aura free tier sleeps after inactivity; first query may take 5–10s to wake.
- Variable-length path queries on large graphs can timeout; keep `limit <= 50` and `hop_depth <= 3`.
- URL-encode spaces in entity names, for example: `GET /graph/entity/OpenAI%20Company`.

---

### ✅ Task 4.1 Complete

The graph layer is now queryable through typed APIs for entity lookup, traversal, connection discovery, partial search, and graph-level stats.

---

## Task 4.2 - NL-to-Graph Query Translator {#task-42}

**What this verifies:** Natural-language graph questions are translated into structured graph intents, disambiguated against Neo4j entities, executed, and returned as a typed NL response.

**Prerequisites:**
- Graph is populated with entities/relations (ingest and process at least one real document first)
- API is running locally
- OpenRouter key configured for LLM translation

---

### Step 1 - Confirm graph has data

```powershell
curl "http://127.0.0.1:8000/api/v1/graph/stats"
```

> ✅ Expected: non-zero `entity_count` and `relation_count`.

---

### Step 2 - Quick NL lookup via GET

```powershell
curl "http://127.0.0.1:8000/api/v1/graph/nl-query?q=Tell+me+about+Rishi+Mehta"
```

> ✅ Expected: `intent` appears (typically `entity_lookup`), and `result` contains entity data or related fallback search output.

---

### Step 3 - Connection question via POST

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/graph/nl-query" -H "Content-Type: application/json" -d "{\"query\":\"How are Rishi Mehta and Gujarat connected?\",\"max_hops\":2,\"limit\":50}"
```

> ✅ Expected: `intent = find_connection` (or a close fallback intent) and `result` includes path-oriented output when both entities resolve.

---

### Step 4 - Traversal question with 2 hops

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/graph/nl-query" -H "Content-Type: application/json" -d "{\"query\":\"What is Rishi Mehta connected to within two hops?\",\"max_hops\":2,\"limit\":50}"
```

> ✅ Expected: `intent = traversal` and `result` contains traversal payload with path/node/edge data if graph edges are present.

---

### Step 5 - Validate response contract

> ✅ Expected `NLGraphResponse` shape:

```json
{
	"original_query": "Tell me about Rishi Mehta",
	"intent": "entity_lookup",
	"confidence": 0.91,
	"reasoning": "single entity lookup",
	"resolved_entities": ["Rishi Mehta"],
	"unresolved": [],
	"cypher_used": "MATCH (e:Entity {name: $name}) RETURN e",
	"result": {
		"entity": {
			"name": "Rishi Mehta",
			"entity_type": "PERSON",
			"description": "...",
			"doc_count": 1
		},
		"direct_relations": [],
		"mentioned_in": ["<doc_id>"],
		"total_relations": 0
	},
	"translation_ms": 42,
	"execution_ms": 17,
	"total_ms": 59
}
```

---

### Step 6 - Demonstrate disambiguation with lowercase input

```powershell
curl "http://127.0.0.1:8000/api/v1/graph/nl-query?q=tell+me+about+rishi+mehta"
```

> ✅ Expected: lowercase input resolves to canonical casing in `resolved_entities` (for example, `Rishi Mehta`).

---

### Step 7 - Demonstrate unresolved entity handling

```powershell
curl "http://127.0.0.1:8000/api/v1/graph/nl-query?q=Tell+me+about+XYZNONEXISTENT"
```

> ✅ Expected: `unresolved` contains unmatched entity names and endpoint still returns a graceful response.

---

### Step 8 - Run Task 4.2 tests

```powershell
pytest tests/test_nl_translator.py -v
pytest tests/test_nl_translator.py -v -m integration
```

> ✅ Expected: unit tests pass for intent parsing, disambiguation, routing, and fallback handling.
> ✅ Expected: integration tests pass when live Neo4j + OpenRouter are configured; otherwise they skip with explicit reason.

---

### ⚠️ Notes

- LLM may misclassify intent for ambiguous queries; check `confidence` and treat values below `0.6` as unreliable.
- Disambiguation partial search picks highest `doc_count`; this can be wrong on very small corpora. Ingest 2+ documents for more reliable ranking.
- `find_connection` requires both entities resolved; when one is unresolved, endpoint returns a graceful partial result instead of failing.

---

### ✅ Task 4.2 Complete

Natural-language graph questions are now translated and executed automatically, with explicit confidence, disambiguation, and execution metadata in response.

---

## Task 5.1 — MCP Tool Base Class & Registry

> Last updated: Task 5.1 - MCP Tool Base Class & Registry
> ⚠️ No API keys required — all steps and tests run fully offline.

**What this verifies:** The tool base class, registry singleton, EchoTool registration, and the two new `/api/v1/chat/tools` endpoints work correctly end-to-end.

**Prerequisites:**
- `.venv` activated
- `docker-compose up -d` running (Qdrant)
- `.env` populated (app must start; tool layer itself requires no external keys)

---

### Step 1 — Start the server

```powershell
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

> ✅ Expected: Startup log includes `"Tool registry initialized"` with `tool_count: 1`.

---

### Step 2 — Inspect registered tools

Open Swagger at `http://127.0.0.1:8000/docs` and call:

```
GET /api/v1/chat/tools
```

or via curl:

```powershell
curl http://127.0.0.1:8000/api/v1/chat/tools
```

> ✅ Expected: JSON array with one entry — the `echo` tool schema including `name`, `description`, and `parameters` (message + repeat).

---

### Step 3 — Execute EchoTool via Swagger

```
POST /api/v1/chat/tools/execute
```

Request body:

```json
{
  "tool_name": "echo",
  "inputs": { "message": "hello", "repeat": 2 }
}
```

> ✅ Expected: `success: true`, `result.echo: "hellohello"`, `tool_name: "echo"`.

---

### Step 4 — Test unknown tool name

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/chat/tools/execute" -H "Content-Type: application/json" -d "{\"tool_name\": \"nonexistent\", \"inputs\": {}}"
```

> ✅ Expected: HTTP 404 with detail message `"Tool 'nonexistent' is not registered."`.

---

### Step 5 — Test missing required parameter (via registry, not HTTP)

Use Swagger or curl to execute echo with an empty inputs dict:

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/chat/tools/execute" -H "Content-Type: application/json" -d "{\"tool_name\": \"echo\", \"inputs\": {}}"
```

> ✅ Expected: HTTP 200 with `success: false` and `error` describing the missing `message` parameter. The endpoint never raises 500 on tool validation failures.

---

### Step 6 — Run unit tests

```powershell
pytest tests/test_tool_base.py tests/test_tool_registry.py -v
```

> ✅ Expected: All tests pass. No external services or API keys needed.

```
tests/test_tool_base.py::test_echo_tool_schema PASSED
tests/test_tool_base.py::test_to_openai_tool_format PASSED
tests/test_tool_base.py::test_echo_tool_execute PASSED
tests/test_tool_base.py::test_echo_tool_repeat PASSED
tests/test_tool_base.py::test_validate_inputs_missing_required PASSED
tests/test_tool_base.py::test_validate_inputs_wrong_type PASSED
tests/test_tool_base.py::test_validate_inputs_enum_constraint PASSED
tests/test_tool_base.py::test_validate_inputs_enum_valid PASSED
tests/test_tool_base.py::test_validate_inputs_all_valid PASSED
tests/test_tool_base.py::test_safe_execute_catches_exception PASSED
tests/test_tool_base.py::test_safe_execute_validation_failure_returns_tool_result PASSED
tests/test_tool_base.py::test_safe_execute_happy_path PASSED
tests/test_tool_base.py::test_safe_execute_fills_default PASSED
tests/test_tool_registry.py::test_register_tool PASSED
tests/test_tool_registry.py::test_register_duplicate_raises PASSED
tests/test_tool_registry.py::test_unregister_tool PASSED
tests/test_tool_registry.py::test_unregister_nonexistent_is_noop PASSED
tests/test_tool_registry.py::test_get_tool_returns_correct_instance PASSED
tests/test_tool_registry.py::test_get_unknown_tool_returns_none PASSED
tests/test_tool_registry.py::test_is_registered_false_for_unknown PASSED
tests/test_tool_registry.py::test_list_tools_returns_schemas PASSED
tests/test_tool_registry.py::test_to_openai_tools_format PASSED
tests/test_tool_registry.py::test_execute_via_registry PASSED
tests/test_tool_registry.py::test_execute_unknown_tool_returns_error_result PASSED
tests/test_tool_registry.py::test_singleton_same_instance PASSED
tests/test_tool_registry.py::test_tool_count_property PASSED
```

---

### ✅ Task 5.1 Complete

The MCP tool foundation is in place. Any tool added in Tasks 5.2–5.4 only needs to extend `BaseTool`, implement four properties, and call `registry.register()` — the Phase 6 agent picks it up automatically via `registry.to_openai_tools()` and `registry.execute()`.

---

## Task 5.2 — Web Search Tool

> Last updated: Task 5.2 - Web Search Tool
> ⚠️ Unit tests run fully offline — no API key required.
> Integration tests require `TAVILY_API_KEY` and/or `SERPER_API_KEY` in `.env`.

**What this verifies:** `WebSearchTool` registers in the tool registry, returns a graceful error when no key is configured, calls Tavily or Serper correctly when a key is present, and falls back from Tavily to Serper automatically on failure.

**Prerequisites:**
- `.venv` activated
- `docker-compose up -d` running (Qdrant)
- `.env` populated with app-required fields

---

### Step 1 — Start server and confirm web_search appears in tool list

```powershell
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

```powershell
curl http://127.0.0.1:8000/api/v1/chat/tools
```

> ✅ Expected: JSON array includes both `echo` and `web_search` entries. Startup log shows `tool_count: 2`.
> ✅ `web_search` schema contains 4 parameters: `query`, `max_results`, `include_answer`, `search_depth`.

---

### Step 2 — Execute with no API keys configured

Ensure `.env` has no `TAVILY_API_KEY` or `SERPER_API_KEY` set (or both empty), then:

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/chat/tools/execute" -H "Content-Type: application/json" -d "{\"tool_name\": \"web_search\", \"inputs\": {\"query\": \"latest AI news\"}}"
```

> ✅ Expected: HTTP 200, `success: false`, `error` message mentions `TAVILY_API_KEY` or `SERPER_API_KEY`.
> ✅ Server does NOT crash — tool still registered and functional otherwise.

---

### Step 3 — Execute with Tavily key configured

Add to `.env`:
```
TAVILY_API_KEY=tvly-xxxxxxxxxxxx
```

Restart server, then:

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/chat/tools/execute" -H "Content-Type: application/json" -d "{\"tool_name\": \"web_search\", \"inputs\": {\"query\": \"latest AI news\", \"max_results\": 3}}"
```

> ✅ Expected: `success: true`, `result.provider_used: "tavily"`, `result.results` array with title, url, snippet, source for each entry.

---

### Step 4 — Test Tavily → Serper fallback

Set an invalid Tavily key and a valid Serper key in `.env`:
```
TAVILY_API_KEY=invalid-key
SERPER_API_KEY=your-real-serper-key
```

Restart, then repeat the execute call above.

> ✅ Expected: `success: true`, `result.provider_used: "serper"` — Tavily failed silently and Serper was used automatically.

---

### Step 5 — Test max_results clamping

```powershell
curl -X POST "http://127.0.0.1:8000/api/v1/chat/tools/execute" -H "Content-Type: application/json" -d "{\"tool_name\": \"web_search\", \"inputs\": {\"query\": \"AI\", \"max_results\": 50}}"
```

> ✅ Expected: `result.total_returned` ≤ 10 regardless of the `max_results: 50` input.

---

### Step 6 — Run unit tests (no API key required)

```powershell
pytest tests/test_web_search.py -v
```

> ✅ Expected: All 18 unit tests pass. No network calls made.

---

### Step 7 — Run integration tests (requires live key)

```powershell
pytest tests/test_web_search.py -v -m integration
```

> ✅ Expected: `test_live_tavily_search` passes if `TAVILY_API_KEY` is set, skipped otherwise.
> ✅ Expected: `test_live_serper_search` passes if `SERPER_API_KEY` is set, skipped otherwise.

---

### ⚠️ Notes

- Tavily free tier: 1000 searches/month — use sparingly during testing.
- Serper free tier: 2500 queries — good for development.
- If both keys are missing the tool still registers, appears in `GET /chat/tools`, and returns a clear error on execute — no app crash.
- `include_answer=True` is Tavily-only; passing it with Serper-only config has no effect (Serper ignores it).

---

### ✅ Task 5.2 Complete

The web search tool is registered and operational. The Phase 6 agent can call `registry.execute("web_search", query="...")` to fetch live results with automatic provider fallback.

---

## Task 5.3 — Gmail & Calendar MCP Tools

> What this verifies: The Gmail and Google Calendar tools are registered, OAuth2 credentials flow correctly, and the agent can answer natural language questions about email and calendar using real data.

### Prerequisites
- ARIA server running locally
- A Google account with Gmail and Calendar enabled
- Google Cloud Console project with OAuth2 credentials created (see steps below)

---

### Step 1 — Verify unconfigured state

```powershell
Invoke-RestMethod -Uri http://localhost:8000/api/v1/auth/status
```

> Expected: `google_configured: false`, `gmail_tool_ready: false`, `calendar_tool_ready: false`

---

### Step 2 — Google Cloud Console setup

1. Go to https://console.cloud.google.com -> **APIs & Services** -> **Library**
2. Search and enable **Gmail API**
3. Search and enable **Google Calendar API**
4. Go to **APIs & Services** -> **OAuth consent screen**
   - App type: **External**
   - Add your email as a **Test user**
5. Go to **APIs & Services** -> **Credentials** -> **Create Credentials** -> **OAuth 2.0 Client IDs**
   - Application type: **Web application**
   - Authorized redirect URI: `http://localhost:8000/api/v1/auth/google/callback`
   - Copy the **Client ID** and **Client Secret**

---

### Step 3 — Add credentials and restart

Add to `.env`:

```env
GOOGLE_CLIENT_ID=<your-client-id>
GOOGLE_CLIENT_SECRET=<your-client-secret>
GOOGLE_REDIRECT_URI=http://localhost:8000/api/v1/auth/google/callback
```

Restart the server.

---

### Step 4 — Complete OAuth2 consent flow

```powershell
Invoke-RestMethod -Uri http://localhost:8000/api/v1/auth/google
```

Copy the `auth_url` from the response, open it in a browser, and complete the consent flow.

---

### Step 5 — Copy refresh token to .env

The callback endpoint returns:

```json
{
  "message": "Authorization successful",
  "access_token": "...",
  "refresh_token": "...",
  "instruction": "Copy GOOGLE_REFRESH_TOKEN to your .env file to persist authorization"
}
```

Add `GOOGLE_REFRESH_TOKEN=<value>` to `.env` and restart the server.

---

### Step 6 — Verify configured state

```powershell
Invoke-RestMethod -Uri http://localhost:8000/api/v1/auth/status
```

> Expected: `google_configured: true`, `gmail_tool_ready: true`, `calendar_tool_ready: true`

---

### Step 7 — Test Gmail search

```powershell
Invoke-RestMethod -Method POST -Uri http://localhost:8000/api/v1/chat/tools/execute `
  -ContentType "application/json" `
  -Body '{"tool_name": "gmail_search", "inputs": {"query": "is:unread", "max_results": 5}}'
```

> Expected: `success: true`, list of messages with `subject`, `sender`, `snippet` fields populated.

---

### Step 8 — Test Calendar fetch

```powershell
Invoke-RestMethod -Method POST -Uri http://localhost:8000/api/v1/chat/tools/execute `
  -ContentType "application/json" `
  -Body '{"tool_name": "google_calendar", "inputs": {"max_results": 5}}'
```

> Expected: `success: true`, list of events with `title`, `start`, `end`, `attendees` fields.

---

### Step 9 — Run unit tests

```powershell
pytest tests/test_gmail_tool.py tests/test_calendar_tool.py tests/test_google_auth.py -v
```

> Expected: All unit tests pass. Integration tests are skipped unless `GOOGLE_REFRESH_TOKEN` is set.

---

### Warnings

> Warning: Google Cloud Console: must enable both **Gmail API** and **Google Calendar API** separately under "APIs & Services".

> Warning: OAuth consent screen must be set to **External** and your email added as a **test user** while app is in testing mode.

> Warning: Access tokens expire in 1 hour — GoogleTokenManager handles refresh automatically, but the first request after a long idle may be slightly slower.

> Warning: Scopes are read-only (gmail.readonly, calendar.readonly) — ARIA cannot send emails or create events.

---

### Task 5.3 Complete

Gmail and Google Calendar tools are registered and operational. The Phase 6 agent can call `registry.execute("gmail_search", query="is:unread")` or `registry.execute("google_calendar")` to answer natural language questions about email and schedule.

---

## Task 5.4 -- GitHub Tool & Custom Tool Template

> What this verifies: The GitHub search tool is registered and returns structured results
> unauthenticated and authenticated. The TOOL_TEMPLATE.py is usable as a 10-minute plug-in
> guide for any future tool.

### Prerequisites
- ARIA server running locally
- GitHub account (token optional for basic repo search)

---

### Step 1 -- List all tools (5 should appear)

```powershell
Invoke-RestMethod -Uri http://localhost:8000/api/v1/chat/tools
```

> Expected: Response includes `echo`, `web_search`, `gmail_search`, `google_calendar`, `github_search`.

---

### Step 2 -- Unauthenticated repo search (no token needed)

```powershell
Invoke-RestMethod -Method POST -Uri http://localhost:8000/api/v1/chat/tools/execute `
  -ContentType "application/json" `
  -Body '{"tool_name": "github_search", "inputs": {"query": "fastapi", "search_type": "repos", "max_results": 5}}'
```

> Expected: `success: true`, results list with `full_name`, `stars`, `language` fields.
> Check server logs for: `GitHub requests are unauthenticated` warning.
> metadata: `"authenticated": false`

---

### Step 3 -- Add GITHUB_TOKEN and verify authenticated

Create a token at https://github.com/settings/tokens (classic, `public_repo` scope is sufficient).
Add to `.env`:

```env
GITHUB_TOKEN=ghp_...
```

Restart server, repeat Step 2.

> Expected: Same results, no unauthenticated warning in logs.
> metadata: `"authenticated": true`

---

### Step 4 -- Issue search

```powershell
Invoke-RestMethod -Method POST -Uri http://localhost:8000/api/v1/chat/tools/execute `
  -ContentType "application/json" `
  -Body '{"tool_name": "github_search", "inputs": {"query": "bug repo:tiangolo/fastapi", "search_type": "issues", "state": "open", "max_results": 5}}'
```

> Expected: `success: true`, issues with `number`, `title`, `labels`, `author` populated.

---

### Step 5 -- PR search

```powershell
Invoke-RestMethod -Method POST -Uri http://localhost:8000/api/v1/chat/tools/execute `
  -ContentType "application/json" `
  -Body '{"tool_name": "github_search", "inputs": {"query": "fix repo:tiangolo/fastapi", "search_type": "prs", "state": "open", "max_results": 5}}'
```

> Expected: `success: true`, results with `is_pull_request: true`.

---

### Step 6 -- Rate limit simulation (invalid token)

Temporarily set `GITHUB_TOKEN=invalid_token_xyz` in `.env`, restart, repeat Step 2.

> Expected: `success: false`, error contains `rate limit` and `GITHUB_TOKEN`.

Restore your real token afterward.

---

### Step 7 -- Run unit tests

```powershell
pytest tests/test_github_tool.py -v
```

> Expected: All 16 unit tests pass. Integration tests skipped unless `GITHUB_TOKEN` is set.

---

### Step 8 -- Run integration tests (requires GITHUB_TOKEN)

```powershell
pytest tests/test_github_tool.py -v -m integration
```

> Expected: Live API calls return real GitHub data.

---

### Warnings

> Warning: Unauthenticated GitHub API is limited to 60 requests/hour. Add GITHUB_TOKEN immediately for development work.

> Warning: Code search (`search_type: "code"`) always requires authentication and will return a clear error without a token.

> Warning: GitHub search API has up to a 10-second indexing delay for newly created content. Do not test with brand new repos or issues.

---

### Task 5.4 Complete

Phase 5 MCP Tool Layer is fully complete -- 5 tools registered (`echo`, `web_search`, `gmail_search`, `google_calendar`, `github_search`). Phase 6 orchestration begins next.

---

## Task 5.4A -- GitHub Tool Extended Validation & Template Readiness

> What this verifies: The GitHub tool contract is stable (schema, clamping, error paths), registry/OpenAI exposure is correct, and the custom tool template/docs are ready for rapid future tool onboarding.

### Prerequisites
- Complete Task 5.4 steps first
- Run commands from the ARIA project root (`aria/`)

---

### Step 1 -- Validate github_search schema contract

```powershell
$tools = Invoke-RestMethod -Uri http://localhost:8000/api/v1/chat/tools
$gh = $tools | Where-Object { $_.name -eq "github_search" }
$gh.parameters | Format-Table name, type, required
```

> Expected: `github_search` exists with exactly 5 parameters: `query`, `search_type`, `max_results`, `sort`, `state`.
> Expected: `search_type` enum contains `repos`, `issues`, `prs`, `code`.

---

### Step 2 -- Validate max_results clamping (input > 30)

```powershell
$resp = Invoke-RestMethod -Method POST -Uri http://localhost:8000/api/v1/chat/tools/execute `
  -ContentType "application/json" `
  -Body '{"tool_name":"github_search","inputs":{"query":"fastapi","search_type":"repos","max_results":100}}'

$resp.result.returned_count
```

> Expected: request succeeds and `returned_count` is never greater than `30`.

---

### Step 3 -- Validate code search credential guard

Temporarily clear `GITHUB_TOKEN` and restart server:

```powershell
Invoke-RestMethod -Method POST -Uri http://localhost:8000/api/v1/chat/tools/execute `
  -ContentType "application/json" `
  -Body '{"tool_name":"github_search","inputs":{"query":"repo:tiangolo/fastapi FastAPI","search_type":"code","max_results":5}}'
```

> Expected: `success: false` with clear error instructing to set `GITHUB_TOKEN`.

---

### Step 4 -- Validate invalid query handling (422 path)

```powershell
Invoke-RestMethod -Method POST -Uri http://localhost:8000/api/v1/chat/tools/execute `
  -ContentType "application/json" `
  -Body '{"tool_name":"github_search","inputs":{"query":"repo:","search_type":"repos"}}'
```

> Expected: `success: false` and error indicates invalid GitHub query.

---

### Step 5 -- Validate registry wiring and OpenAI tool exposure

```powershell
python -c "from tools.registry import get_registry; r=get_registry(); print('registered=', r.is_registered('github_search')); print('in_openai_tools=', any(t.get('function',{}).get('name')=='github_search' for t in r.to_openai_tools()))"
```

> Expected output:
> `registered= True`
> `in_openai_tools= True`

---

### Step 6 -- Validate tool documentation assets exist

```powershell
Test-Path tools/TOOL_TEMPLATE.py
Test-Path tools/TOOLS_REGISTRY.md
```

> Expected: both commands return `True`.

---

### Step 7 -- Run focused tests for registry + GitHub tool

```powershell
pytest tests/test_github_tool.py tests/test_tool_registry.py -v
```

```powershell
pytest tests/test_github_tool.py -v -m integration
```

> Expected: unit tests pass. Integration tests pass with live credentials; otherwise they skip with explicit reason.

---

### Completion Checklist

- `github_search` schema is listed with correct parameters and enums.
- Repo/issue/PR search returns structured results.
- `max_results` clamps at 30.
- Code search fails gracefully when token is missing.
- Invalid query fails gracefully without crashing API.
- Registry confirms `github_search` is registered and exposed to `to_openai_tools()`.
- Template and registry documentation files are present.

---

### Task 5.4A Complete

GitHub tool behavior is verified across happy path, edge cases, and integration wiring. The custom tool template pipeline is ready for rapid addition of future MCP tools.

---

## Phase 6 - Orchestration Agent (Industry Runbook)

This runbook validates all Phase 6 goals in one place:

- 6.1 Agent core with iterative tool-use loop
- 6.2 Conversation memory and session management
- 6.3 Streaming response with SSE (`tool_call`, `tool_result`, `delta`)
- 6.4 Master `POST /api/v1/chat/` endpoint

Use this section as the primary execution guide for QA, demos, and release sign-off.

### Environment readiness (must pass before test execution)

- API running: `uvicorn main:app --host 0.0.0.0 --port 8000 --reload`
- Qdrant running: `docker compose up -d`
- At least one ingested document processed to `completed` for RAG-focused tests
- `OPENROUTER_API_KEY` configured
- Optional but recommended for multi-tool tests: `TAVILY_API_KEY`

Open Swagger:

```powershell
start http://127.0.0.1:8000/docs
```

---

### 6.1 Validation - Agent loop (`POST /api/v1/chat/agent`)

#### Step 1 - Verify available tools

Swagger operation: `GET /api/v1/chat/agent/tools`

Expected:
- includes internal tools: `rag_search`, `graph_query`, `fusion_search`
- includes registered MCP tools: `echo`, `web_search`, `gmail_search`, `google_calendar`, `github_search` (depending on setup)

#### Step 2 - RAG-oriented question (ready payload)

Swagger operation: `POST /api/v1/chat/agent`

```json
{
	"query": "What are the main topics covered in the ingested documents?",
	"session_id": null,
	"max_iterations": 10,
	"doc_filters": null,
	"tools_override": null
}
```

Expected:
- `answer` non-empty
- `tool_calls_made >= 1`
- `steps[]` contains `tool_name = rag_search`
- final step has `was_final = true`

#### Step 3 - Graph-oriented question (ready payload)

```json
{
	"query": "What entities and relationships are present in the knowledge graph?",
	"session_id": null,
	"max_iterations": 10,
	"doc_filters": null,
	"tools_override": null
}
```

Expected:
- at least one step with `tool_name = graph_query`

#### Step 4 - Multi-tool behavior (ready payload)

```json
{
	"query": "Search recent AI agent news and compare it with my uploaded documents.",
	"session_id": null,
	"max_iterations": 10,
	"doc_filters": null,
	"tools_override": null
}
```

Expected:
- `tool_calls_made >= 2`
- steps show multiple tool types (for example `web_search` + `rag_search`)

#### Step 5 - tools_override behavior (ready payload)

```json
{
	"query": "hello world",
	"session_id": null,
	"max_iterations": 5,
	"doc_filters": null,
	"tools_override": [
		"echo"
	]
}
```

Expected:
- if any tool is called, it is only `echo`

---

### 6.2 Validation - Session memory + CRUD (`/api/v1/chat/sessions`)

#### Step 1 - Create session (ready payload)

Swagger operation: `POST /api/v1/chat/sessions`

```json
{}
```

Alternative explicit id:

```json
{
	"session_id": "phase6-demo-session-001"
}
```

Expected:
- response includes `session_id`, `created_at`, `updated_at`, `message_count`, `approx_tokens`, `messages`

#### Step 2 - List sessions

Swagger operation: `GET /api/v1/chat/sessions`

Expected:
- created session appears in `sessions[]`

#### Step 3 - Get session

Swagger operation: `GET /api/v1/chat/sessions/{session_id}`

Expected:
- returns the exact session

#### Step 4 - Delete session

Swagger operation: `DELETE /api/v1/chat/sessions/{session_id}`

Expected:
- response is `{ "session_id": "...", "deleted": true }`
- subsequent `GET` returns `404`

---

### 6.3 + 6.4 Validation - SSE streaming master endpoint (`POST /api/v1/chat/`)

Swagger operation: `POST /api/v1/chat/`

Ready payload (with filters):

```json
{
	"message": "Compare what my documents say about RAG with graph relationships about the same entities.",
	"session_id": "phase6-demo-session-002",
	"doc_filters": {
		"doc_ids": null,
		"doc_types": [
			"pdf",
			"txt"
		],
		"filename": null
	},
	"max_iterations": 10,
	"tools_override": null
}
```

Minimal payload (auto session):

```json
{
	"message": "Summarize my uploaded documents.",
	"session_id": null,
	"doc_filters": null,
	"max_iterations": 10,
	"tools_override": null
}
```

Expected stream events:
- `event: delta`
- `event: tool_call`
- `event: tool_result`
- `event: final_answer`
- `event: done`

Important note:
- Swagger can execute this endpoint, but event visibility is better in terminal clients for long streams.

Optional terminal verification:

```powershell
curl -N -X POST "http://127.0.0.1:8000/api/v1/chat/" -H "Content-Type: application/json" -d "{\"message\":\"Summarize my uploaded documents.\",\"session_id\":\"phase6-terminal-001\",\"doc_filters\":null,\"max_iterations\":10,\"tools_override\":null}"
```

---

### Conversation memory continuity check (6.2 + 6.4 combined)

1. Create a session via `POST /api/v1/chat/sessions`.
2. Send message A to `POST /api/v1/chat/` with that `session_id`.
3. Send message B with same `session_id` that references message A.
4. Fetch `GET /api/v1/chat/sessions/{session_id}`.

Expected:
- `message_count` increases by 2 per chat turn (user + assistant)
- second answer reflects continuity from prior turn

---

### Failure-mode tests (industry gate)

#### Empty message

Swagger `POST /api/v1/chat/` payload:

```json
{
	"message": "",
	"session_id": null,
	"doc_filters": null,
	"max_iterations": 10,
	"tools_override": null
}
```

Expected: `422 Unprocessable Entity`

#### Unknown session retrieval

Swagger: `GET /api/v1/chat/sessions/non-existent-id`

Expected: `404 Session not found`

#### Unknown session delete

Swagger: `DELETE /api/v1/chat/sessions/non-existent-id`

Expected: `404 Session not found`

---

### Sign-off matrix

| Requirement | Endpoint(s) | Pass criteria |
|---|---|---|
| 6.1 iterative tool-use loop | `GET /api/v1/chat/agent/tools`, `POST /api/v1/chat/agent` | Tool steps are present and final answer returns correctly |
| 6.2 session memory + CRUD | `POST/GET/DELETE /api/v1/chat/sessions*` | Session lifecycle works and history is retrievable |
| 6.3 SSE events | `POST /api/v1/chat/` | Stream contains `tool_call`, `tool_result`, `delta` events |
| 6.4 master chat endpoint | `POST /api/v1/chat/` | Accepts `message`, `session_id`, optional `doc_filters`, returns streaming answer |

---

### Focused regression commands

```powershell
$env:VIRTUAL_ENV = "C:\Users\mehta\Desktop\ARIA\aria\.venv"
python -m pytest tests/test_agent.py tests/test_health.py tests/test_config.py -v
```

Expected:
- all tests pass

---

### Phase 6 complete when

- `POST /api/v1/chat/agent` shows stable iterative tool orchestration
- `POST /api/v1/chat/` streams SSE events and final answer successfully
- session CRUD endpoints pass create/list/get/delete checks
- conversation continuity is verified using the same `session_id`
