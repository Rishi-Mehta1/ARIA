## Task 1.3 — Database & Storage Setup

- core/database.py
  Added a new infrastructure module that centralizes Qdrant and Neo4j singleton client management plus local storage initialization. It safely initializes the aria_documents vector collection, enforces Neo4j uniqueness constraints, and closes the Neo4j driver on shutdown. This file connects startup and health behavior in the API to real persistence backends.

- main.py
  Updated application startup to initialize local folders, Qdrant collection, Neo4j constraints, and embedding pre-warm in a deterministic order. Updated health service checks to use shared database singletons rather than inline clients so behavior is consistent across app code. Added shutdown cleanup by closing the Neo4j driver.

- core/config.py
  Added QDRANT_COLLECTION_NAME, LOCAL_STORAGE_PATH, and LOCAL_TMP_PATH settings with defaults tuned for this project. This keeps all persistence paths and collection naming configurable via environment variables. These values are consumed by core/database.py and tests.

- .env.example
  Added documented keys for QDRANT_COLLECTION_NAME, LOCAL_STORAGE_PATH, and LOCAL_TMP_PATH. This makes environment setup explicit for anyone running ARIA locally or in CI. It aligns environment documentation with runtime settings.

- .gitignore
  Added storage/ so uploaded and temporary local files are never committed. This prevents large or sensitive local artifacts from entering version control. It supports the local file-store design decision for ARIA.

- tests/test_database.py
  Added integration-oriented tests covering Qdrant collection initialization, Neo4j connectivity verification, and local storage directory creation. These tests validate that startup dependencies are wired correctly before feature logic is added. They support regression safety for future ingestion and RAG work.

What's now possible: ARIA can now reliably initialize and health-check its vector store, graph database, and local file storage layer at startup, enabling the next phase of ingestion and retrieval workflows.

## Task 1.4 - Config & Secrets Management

- core/config.py
  Refactored configuration into a hardened settings module with explicit validators, computed fields, grouped configuration models, and cached singleton loading. This change enforces strict typing for critical runtime inputs while still exposing convenience groupings for clarity. It establishes a reliable foundation for safe startup and predictable config behavior across services.

- core/secrets.py
  Added a dedicated startup secrets audit utility that reports pass/fail, full missing key details, and non-fatal warnings in one structured payload. This separates operational checks from static model definitions so startup behavior is easier to reason about and log. It prepares ARIA for deployment gates and environment health checks in CI/CD.

- main.py
  Updated lifespan startup to run secrets audit before any dependency initialization and fail fast with actionable logs if required secrets are invalid. This prevents partial boot and runtime surprises when requests arrive. It directly connects config hardening to runtime reliability.

- core/database.py
  Migrated database initialization to use `get_settings()` rather than static config objects, aligning it with cached singleton settings behavior. This ensures all database connections consume one validated config source. It reduces drift risk when environment values change between runs.

- core/llm.py
  Switched LLM and embedding initialization to `get_settings()` so model and endpoint selection come from the same validated settings singleton. This keeps language model client setup consistent with the new secrets strategy. It also supports future dynamic profile extensions from one config root.

- core/logger.py
  Updated logger setup to read log level via `get_settings()` so coercion and validation rules are always honored before logging initializes. This centralizes log configuration behavior and removes direct dependency on mutable globals. It supports safer production logging defaults.

- .env.example
  Reorganized env keys into clear sections for LLM, Qdrant, Neo4j, embeddings, storage, and app settings. This improves onboarding and reduces misconfiguration risk by making expected values explicit. It now mirrors the structured configuration model used by runtime code.

- tests/test_config.py
  Added focused tests for settings singleton behavior, validators, coercion rules, computed fields, and secrets audit outcomes using monkeypatch-only env overrides. These tests avoid real `.env` coupling and protect against regressions in config safety controls. They provide confidence for startup enforcement before entering Phase 2.

- Testing-Guide.md
  Rebuilt the full guide in a professional, sectioned format covering Tasks 1.1 through 1.4 with clear prerequisites, executable commands, expected outputs, and troubleshooting hints. This turns testing instructions into an operational runbook rather than a raw checklist. It creates a consistent template for all future task updates.

What's now possible: ARIA can enforce strict startup-time config and secret integrity checks, surface complete remediation guidance in logs, and safely gate all Phase 2 feature work behind a validated runtime environment.

## Task 2.1 - File Upload Endpoint

- [created] ingestion/models.py
  Added ingestion domain models for document type, lifecycle status, persisted record shape, and upload response payloads. These models standardize ingestion contracts and prevent route logic from carrying ad-hoc dict structures. They establish the canonical data layer for future parsing and chunking steps.

- [created] ingestion/registry.py
  Added an in-memory document registry with singleton access and status mutation helpers. This gives the API a tracking surface for `doc_id` records immediately, without introducing persistent dependencies yet. It is the bridge between upload endpoints and later background processing orchestration.

- [created] ingestion/validators.py
  Added strict validation for file extension, filename presence, file size limits, and URL scheme checks. This centralizes pre-ingestion safety checks so route handlers stay clean and behavior remains consistent. It reduces malformed input risk before disk writes or downstream processing.

- [created] ingestion/storage.py
  Added async local file persistence using `aiofiles`, saving each upload under `LOCAL_STORAGE_PATH/<doc_id>/`. Added cleanup logic that removes partially written folders when errors occur. This makes ingestion durable and deterministic while preserving isolation between document uploads.

- [modified] api/routes/ingest.py
  Replaced placeholder endpoint with `POST /upload` and `POST /upload-url` flows that validate input, generate `doc_id`, persist/register records, and return typed responses. Added metadata JSON parsing and cleanup-on-failure behavior for file uploads. This turns ingestion from a liveness stub into a real entrypoint for Phase 2 document pipelines.

- [modified] requirements.txt
  Added `aiofiles` to support non-blocking file persistence in upload handling. This keeps endpoint responsiveness stable during file writes and aligns implementation with async FastAPI patterns. It is required for ingestion storage functions to run.

- [created] tests/test_ingest_upload.py
  Added async endpoint tests covering successful uploads (`pdf`, `docx`, `txt`), invalid extension rejection, size limit rejection, URL ingestion success/failure, and on-disk file existence checks. Tests isolate storage with `tmp_path` and monkeypatched environment settings to avoid touching real runtime paths. This provides baseline regression protection as ingestion grows.

- [modified] Testing-Guide.md
  Appended a new professional Task 2.1 testing section with executable PowerShell commands for Swagger upload, curl upload, URL ingestion, storage verification, and pytest execution. Included troubleshooting notes for common multipart and filesystem issues. This keeps verification repeatable for local development and demos.

What's now possible: ARIA now has a production-style ingestion entrypoint that accepts files and URLs, validates and stores inputs safely, issues trackable `doc_id` records, and is covered by focused endpoint tests to support the next parsing and chunking phase.

## Task 2.2 - Text Extraction & Chunking

- [created] ingestion/extractors.py
  Added extractor implementations for PDF, DOCX, TXT, and URL with a shared `ExtractedDocument` output model and a type-based factory. Each extractor captures source-specific metadata and normalizes text to reduce noise before chunking. Added `ExtractionError` to provide explicit, document-type-aware failure reasons.

- [created] ingestion/chunker.py
  Added recursive character-level splitting with separator fallback, overlap handling, minimum chunk filtering, and chunk-level metadata enrichment. Chunk outputs now include deterministic chunk IDs, text offsets, and inherited source metadata. Logging emits chunk count and average chunk size for ingestion observability.

- [created] ingestion/pipeline.py
  Added orchestration that updates registry status, runs extraction (URL async, file types in executor), and then chunks extracted text. Pipeline now centralizes extraction/chunking control flow and status/error handling boundaries. This keeps API endpoints lightweight while preserving a single ingestion execution path.

- [modified] api/routes/ingest.py
  Added `POST /process/{doc_id}` to trigger background extraction/chunking and `GET /status/{doc_id}` to inspect current record state. The process endpoint validates registry existence and blocks duplicate processing attempts. This enables non-blocking ingestion progression where clients can poll status while work runs in the background.

- [modified] requirements.txt
  Added `pymupdf`, `python-docx`, and `crawl4ai` to support extraction across PDF, DOCX, and URL sources. Included note that `asyncio` is stdlib to avoid unnecessary installs. This aligns runtime dependencies with the new extraction pipeline.

- [created] tests/test_extraction.py
  Added extraction tests that generate PDF/DOCX/TXT fixtures programmatically, mock URL crawling behavior, and verify encrypted PDF error handling. No binary fixtures are committed, keeping tests deterministic and repository-safe. This validates extractor correctness and error paths before embedding integration.

- [created] tests/test_chunker.py
  Added tests for chunk count behavior, overlap correctness, min-size filtering, metadata inheritance, and unique chunk IDs. These checks guard against silent regressions in chunk quality and metadata structure. The suite ensures chunks are structurally ready for vector embedding.

- [modified] Testing-Guide.md
  Appended a professional Task 2.2 verification section covering dependency install, upload/process/status flow, log inspection, and extraction/chunker test execution. Added troubleshooting notes for crawl4ai bootstrap downloads, PyMuPDF import aliasing, and DOCX table edge cases. This provides a repeatable operator runbook for validating extraction and chunking.

What's now possible: ARIA can now transform uploaded files and URLs into metadata-rich, overlap-aware chunks that are immediately ready to be passed into the embedding model and vector upsert flow in Task 2.3.

## Task 2.3 - Embedding Generation & Vector Storage

- [created] rag/embedder.py
  Added batched chunk embedding generation with optional L2 normalization and robust bad-chunk skipping behavior. Query embedding support includes a bounded in-memory cache to avoid repeated embedding work for identical prompts. This module provides the embedding boundary between chunk generation and vector persistence.

- [created] rag/vector_store.py
  Added deterministic-id Qdrant upsert logic that stores both vector and rich chunk payload metadata. Includes document-level delete support and collection statistics introspection to simplify lifecycle operations and diagnostics. Deterministic UUIDs make re-ingestion idempotent and safe.

- [modified] ingestion/pipeline.py
  Extended orchestration with a full `run()` path: extract → chunk → embed → upsert, plus final status transitions and timing logs. On success, documents are marked `completed`; on failure, status is updated with an error message. This turns ingestion into a full end-to-end processing pipeline.

- [modified] api/routes/ingest.py
  Updated processing trigger to run the full pipeline, not only extraction/chunking. Added list endpoint (`GET /ingest/`) and delete endpoint (`DELETE /ingest/{doc_id}`) to support document lifecycle management and cleanup. These endpoints expose operational controls needed as corpus size grows.

- [modified] requirements.txt
  Ensured required vector/embedding dependencies are available (`qdrant-client`, `sentence-transformers`, `numpy`) and preserved note for stdlib `asyncio`. This aligns environment setup with the new embedding and upsert runtime paths. It reduces runtime import failures during pipeline execution.

- [created] tests/conftest.py
  Added global pytest guard that aborts test execution unless running inside the project `.venv`. This prevents accidental cross-environment test runs that can mask dependency mismatches. It now protects all current and future test suites automatically.

- [created] tests/test_embedder.py
  Added unit tests for embedding count, vector dimensions, normalization behavior, query embeddings, batch sizing, and bad-chunk handling. Tests rely on controlled embedding mocks to keep behavior deterministic and fast. This secures embedder correctness independent of external model latency.

- [created] tests/test_vector_store.py
  Added tests for Qdrant upsert verification, deterministic UUID stability, idempotency, delete-by-doc-id, and stats shape. These tests validate both correctness and operational safety properties of vector persistence. They provide confidence that vector lifecycle actions work as expected.

- [modified] Testing-Guide.md
  Appended Task 2.3 verification runbook covering `.venv` guard behavior, Swagger-driven pipeline run, status polling, dashboard verification, and focused test execution. Added troubleshooting notes for guard-trigger behavior, model first-run downloads, and Qdrant connectivity. This gives operators a practical checklist for validating end-to-end ingestion completion.

What's now possible: The full ingestion pipeline is end-to-end complete (upload → extract → chunk → embed → store), and Phase 3 RAG semantic search can begin directly on persisted chunk vectors.

## Task 2.4 - Entity & Relationship Extraction

- [created] graph/models.py
  Added graph domain Pydantic models for entities, relations, and extraction results. This introduces a strict typed contract for normalization, relation linkage, and per-chunk extraction telemetry. It becomes the canonical schema used by the extractor, persistence layer, and downstream graph APIs.

- [created] graph/extractor.py
  Added an LLM-driven extractor with a strict JSON system prompt, parse-failure fallback, normalization for entity names and relation labels, and relation/entity consistency checks. The extractor processes chunks concurrently with `asyncio.gather` under a semaphore cap of 5 to protect against rate limiting while preserving throughput. A singleton factory now exposes the extractor for reuse from the ingestion pipeline.

- [created] graph/neo4j_store.py
  Added a dedicated Neo4j persistence adapter with document upsert, batched entity/relation upsert, single-entity graph lookup, and document graph deletion with orphan cleanup. Upserts create `Document`, `Entity`, `MENTIONS`, and `RELATES_TO` structures linked by `doc_id` and `chunk_id` for traceability. Returned stats capture entities, relations, chunk count, and total write duration.

- [modified] graph/__init__.py
  Exported graph models, extractor, and Neo4j store symbols through package-level imports. This makes graph-layer access consistent with the rest of the project singleton pattern. It simplifies integration points in routes and pipelines.

- [modified] ingestion/pipeline.py
  Extended the pipeline with a final graph stage after vector upsert: upsert document node, run chunk-level extraction, and persist entities/relationships in Neo4j. Introduced a new `PipelineResult` model returning vector and graph upsert counters in a single response contract. Pipeline completion logging now reports both Qdrant and Neo4j outcomes for each document.

- [modified] api/routes/ingest.py
  Updated `POST /process/{doc_id}` to return the typed `PipelineResult` processing envelope and store final pipeline output in `DocumentRecord.metadata` for retrieval from `GET /status/{doc_id}`. Background processing now captures and persists graph-stage completion stats automatically. Updated `DELETE /ingest/{doc_id}` to remove Neo4j graph data before Qdrant and local-file cleanup for full multi-store consistency.

- [modified] tests/conftest.py
  Kept the existing `.venv` hard guard in place and added integration-aware test collection behavior. Tests marked `integration` are now skipped when `NEO4J_URI` is absent, which keeps local/CI runs fast when cloud credentials are unavailable. This preserves strict environment safety while enabling optional Neo4j integration coverage.

- [created] tests/test_graph_extractor.py
  Added unit tests for entity extraction, relation extraction, normalization rules, malformed JSON fallback, short-chunk skip behavior, and semaphore concurrency bounds. LLM calls are fully mocked so tests stay deterministic and fast. This suite validates correctness of the graph extraction logic without external dependencies.

- [created] tests/test_neo4j_store.py
  Added integration tests for document upsert, entity node creation, relation edge creation, mentions linkage, idempotency, graph deletion, and entity graph fetch behavior. All tests are marked `@pytest.mark.integration` to support selective execution with live Neo4j credentials. These tests validate real persistence semantics and cleanup guarantees against Neo4j.

- [modified] Testing-Guide.md
  Appended a complete Task 2.4 operational runbook with exact commands, expected responses, and Neo4j verification Cypher blocks. The section now documents full upload → process → status verification including `metadata.pipeline_result` graph metrics. It also includes practical notes for rate limits, malformed JSON tolerance, and Aura free-tier instability.

What's now possible: Phase 2 ingestion is fully complete: a single upload → process call populates Qdrant with vectors AND Neo4j with a knowledge graph simultaneously, and the system is ready for Phase 3 RAG query engine.

## Task 2.5 - Ingestion Status & Listing Endpoints

- [modified] ingestion/models.py
  Added dedicated response contracts for document status, paginated listing, and ingestion summary. The status response now carries flattened pipeline outputs and computed fields (`age_seconds`, `is_queryable`) so clients no longer need to decode metadata themselves. This gives the API a stable presentation layer for registry-backed document management.

- [modified] ingestion/registry.py
  Added query-oriented registry methods for filtered pagination and aggregate summarization. Pagination now supports status/doc-type filters, stable newest-first sorting, and returns both page data and total count. Summary aggregation now computes by-status/by-type counts and totals for chunks, vectors, entities, relations, storage bytes, and pipeline duration.

- [modified] api/routes/ingest.py
  Upgraded `GET /status/{doc_id}` to return enriched status output with flattened pipeline metrics and computed lifecycle fields. Replaced basic list output with paginated and filterable `GET /ingest/` plus `page_size` safety limits, and added `GET /ingest/summary` for aggregate operational visibility. Route behavior now exposes lifecycle and performance signals required for UI dashboards and admin workflows.

- [created] tests/test_ingest_status.py
  Added end-to-end endpoint tests for unknown status lookup, pending/completed status payloads, age calculation, pagination contract, filter behavior, sort ordering, summary counters, and summary route precedence. Tests also validate hard-limit behavior for oversized `page_size`. This suite locks in Task 2.5 behavior and prevents regressions in document lifecycle observability.

- [modified] Testing-Guide.md
  Appended a complete operational runbook for Task 2.5 with exact PowerShell commands, expected response shapes, and validation flow across upload, status polling, paginated listing, filtering, and summary checks. Added warning notes for route shadowing, page-size constraints, and timezone handling nuances. This keeps implementation and verification documentation in sync for contributors and operators.

What's now possible: Phase 2 is now fully complete, every document has a trackable lifecycle from upload to queryable, and the system is ready to enter Phase 3 RAG engine.

## Task 3.1 - Semantic Search Module

- [created] rag/models.py
  Added shared RAG domain contracts for search filters, chunk-level retrieval results, and semantic request/response payloads. These models provide a stable API/data boundary for Tasks 3.1 through 3.4. The response schema now carries both relevance score and source metadata required for downstream reranking and answer synthesis.

- [modified] rag/vector_store.py
  Extended the existing singleton-backed vector adapter with `semantic_search(...)` that performs filtered top-K retrieval in Qdrant. The method now builds Qdrant filters from `doc_ids`, `doc_types`, and partial filename text, applies score-threshold filtering, and maps scored points into typed chunk results with safe defaults. Structured logs capture vector norm, filters, returned result count, and total search latency.

- [created] rag/searcher.py
  Added a semantic search orchestrator that validates inputs, computes query embeddings, executes vector retrieval, and returns a timed semantic response payload. A convenience `search_by_doc(...)` wrapper is included for single-document scoped queries. The module exposes a singleton `get_searcher()` for consistent service reuse across API routes.

- [modified] api/routes/query.py
  Replaced placeholder query routes with production semantic endpoints: global semantic search and document-scoped semantic search. Route-level validation now ensures filtered `doc_ids` exist and are in `completed` status before retrieval is attempted, returning explicit 400/404 errors when not queryable. The query root endpoint now advertises `/semantic` and upcoming `/rag` and `/graph` capabilities.

- [created] tests/test_semantic_search.py
  Added a focused Task 3.1 test suite with both unit coverage and live-Qdrant integration coverage for ranking, filtering, thresholding, and endpoint validation behavior. Integration tests are explicitly marked and dynamically skipped if Qdrant is unreachable, while unit tests mock dependencies for deterministic fast validation. This test module secures semantic retrieval behavior before hybrid search and reranker layering.

- [modified] rag/__init__.py
  Added exports for semantic models and searcher entry points so other modules can import Task 3.1 primitives from a single package surface. This keeps the RAG package API coherent as retrieval features expand. It also reduces import scattering as Tasks 3.2 and 3.3 build on these abstractions.

- [modified] Testing-Guide.md
  Appended a complete Task 3.1 runbook with exact commands for semantic endpoint verification, score ordering checks, threshold behavior, scoped-document search, and split test execution by unit vs integration. Included expected JSON response shape and operational troubleshooting notes for empty results, missing ingested corpus, and Qdrant availability. This keeps implementation and operator validation aligned.

What's now possible: semantic search is now live, and the foundation for hybrid search (3.2) and reranking (3.3) is in place.

## Task 3.2 - Hybrid Search

- [created] rag/bm25_index.py
  Added an in-memory BM25 retrieval layer based on `rank_bm25` with chunk-level indexing, idempotent insert behavior by `chunk_id`, and per-document removal support. The index applies the same `SearchFilter` contract used by semantic search so both retrievers can be aligned under shared filtering semantics.

- [created] rag/fusion.py
  Added Reciprocal Rank Fusion (RRF) implementation to merge semantic and BM25 rankings into one ordered candidate list. The fusion layer supports weighted blending and produces unified `ChunkResult` outputs, including BM25-only fallback mapping when semantic hits are absent.

- [modified] rag/models.py
  Added `HybridSearchRequest` and `HybridSearchResponse` contracts for Task 3.2, including request controls for RRF constant and retriever weights. Added model-level validation enforcing `semantic_weight + bm25_weight == 1.0` to prevent invalid ranking configurations at request parse time.

- [modified] rag/searcher.py
  Extended `SemanticSearcher` with asynchronous `hybrid_search(...)` that concurrently executes semantic retrieval and BM25 retrieval, fuses them via RRF, applies thresholding, trims to top-k, and returns overlap/coverage stats. This module now serves both semantic-only and hybrid retrieval orchestration paths.

- [modified] ingestion/pipeline.py
  Integrated BM25 indexing into ingestion so every chunk produced during processing is added to the in-memory lexical index before embedding/upsert continues. This ensures hybrid search candidates remain synchronized with newly processed documents without requiring a separate indexing job.

- [modified] api/routes/ingest.py
  Extended document deletion flow to remove corresponding chunks from BM25 index after vector cleanup. This keeps lexical and vector retrieval stores consistent when documents are removed from the system.

- [modified] api/routes/query.py
  Added `POST /query/hybrid` endpoint wired to hybrid orchestration and reusing the same completed-doc validation gate for filtered `doc_ids`. Updated query root endpoint listing to include `/hybrid` as an available retrieval endpoint.

- [modified] requirements.txt
  Added `rank-bm25` dependency required by the BM25 lexical retrieval index implementation. This completes the runtime dependency chain for hybrid search functionality.

- [created] tests/test_hybrid_search.py
  Added focused hybrid retrieval tests covering RRF ordering, weight validation, BM25 keyword contribution, overlap accounting, filter behavior, top-k trimming, and BM25 index lifecycle operations. The suite emphasizes deterministic unit-level behavior and protects the fusion pipeline before reranker integration.

- [modified] rag/__init__.py
  Updated package exports to include hybrid models, BM25 index utilities, and fusion helper for cleaner imports across API and service layers. This keeps the RAG package surface consistent as retrieval capabilities expand.

- [modified] Testing-Guide.md
  Appended a full Task 3.2 runbook with semantic-vs-hybrid comparison steps, keyword-heavy validation scenarios, weight-tuning checks, and pytest commands. Included operational caution that BM25 index is in-memory and must be repopulated after server restart.

What's now possible: hybrid search combining keyword precision with semantic recall is live — Task 3.3 reranker now has a richer, higher-recall candidate list to work with.

## Task 3.3 - Reranking & Context Window Packing

- [created] rag/reranker.py
  Added configurable reranker service with `local`, `cohere`, and `none` backends plus lazy backend initialization for production-safe startup behavior. The reranker now standardizes top-N truncation, overwrites scores with backend relevance signals, and logs latency and IO counts for observability.

- [created] rag/context_packer.py
  Added context packing primitives that greedily fit reranked chunks into a character budget while preserving citation metadata. The module also formats a grounded prompt template with `[N]` citation rules and returns structured packing statistics.

- [modified] rag/models.py
  Added `RerankRequest` and `RerankResponse` contracts to represent end-to-end rerank pipeline inputs and outputs. Response now carries packed context, reranked chunk list, and timing breakdown for retrieval/reranking/total latency.

- [modified] rag/searcher.py
  Extended `SemanticSearcher` with `retrieve_and_rerank(...)` to orchestrate retrieval headroom (`top_k * 3`), reranking, thresholding, and context packing in one call. This now supports both hybrid and semantic-only candidate generation before reranking.

- [modified] api/routes/query.py
  Added `POST /query/rerank` endpoint with existing completed-doc validation for filtered doc_ids. Query router root metadata now advertises `/rerank` as an available endpoint.

- [modified] core/config.py
  Added reranker-related settings (`RERANKER_BACKEND`, `COHERE_API_KEY`, `MAX_CONTEXT_CHARS`, `RERANKER_TOP_N`) with validation. These settings now feed backend selection and packing defaults at runtime.

- [modified] .env.example
  Added a dedicated reranker section documenting backend selection and context/rerank defaults. This makes switching between local/cohere/none explicit for operators.

- [modified] requirements.txt
  Added optional `cohere` dependency to support hosted reranking backend when configured. Existing sentence-transformers dependency remains the local cross-encoder implementation path.

- [created] tests/test_reranker.py
  Added unit tests for backend behavior, score replacement, sorting guarantees, passthrough semantics, cohere index mapping, and empty-input safety. This suite validates reranker correctness without requiring live model API calls.

- [created] tests/test_context_packer.py
  Added tests for char budget enforcement, max chunk limits, citation numbering continuity, dropped-chunk accounting, citation formatting styles, and prompt composition. This protects prompt-context assembly behavior before final LLM answer generation wiring.

- [modified] rag/__init__.py
  Updated package exports to include reranker and context packer primitives for clean imports across API and orchestration layers. This keeps RAG module surface coherent as retrieval pipeline matures.

- [modified] Testing-Guide.md
  Appended Task 3.3 verification runbook covering side-by-side endpoint comparisons, backend switching checks, packed context inspection, and focused pytest execution. Added practical notes for first-run local model download and expected rerank latency overhead.

What's now possible: the full retrieval pipeline (hybrid fetch → rerank → context pack → citation-marked prompt) is complete — Task 3.4 just wires this into an LLM call and returns a grounded answer.

## Task 3.4 - /query/rag Endpoint

- [created] rag/generator.py
  Added a dedicated RAG answer generator that builds grounded prompts, calls the OpenRouter-backed `LLMClient`, and returns structured generation metrics. It now appends formatted citations when enabled and exposes a singleton `get_generator()` for route-level reuse.

- [modified] rag/models.py
  Added Phase 3.4 contracts for `CitedChunk`, `RAGRequest`, `RAGContext`, and `RAGResponse` so retrieval and generation can share one typed pipeline boundary. Existing semantic/hybrid/rerank models were preserved to keep previously shipped endpoints stable.

- [modified] rag/context_packer.py
  Extended packed-context output to include `context_string`, `cited_chunks`, and `citation_map`, with compatibility properties for existing callers. Added `format_citations_for_response(...)` to provide consistent source formatting for final generated answers.

- [modified] rag/searcher.py
  Refactored `retrieve_and_rerank(...)` to produce a richer `RAGContext` containing strategy, source mapping, and chunk-count telemetry in addition to timing fields. The method still accepts legacy `RerankRequest` inputs, preserving backward compatibility for `/query/rerank` while powering `/query/rag`.

- [modified] api/routes/query.py
  Added `POST /query/rag` with request validation, completed-doc filter checks, async-safe LLM generation via `run_in_executor`, and full `RAGResponse` assembly. Updated `/query/rerank` to map the shared `RAGContext` back into `RerankResponse`, and removed `/rag` from the "coming soon" list.

- [modified] rag/__init__.py
  Updated package exports to include the new generator types and Phase 3.4 RAG models. This keeps the RAG module import surface coherent as retrieval and generation now operate as one pipeline.

- [created] tests/test_rag_endpoint.py
  Added unit tests for answer presence, response-shape completeness, source toggles, validation errors, timing fields, and citation-map consistency. Added integration tests for end-to-end `/query/rag`, hybrid-vs-semantic strategy behavior, and reasoning field population when enabled.

- [modified] Testing-Guide.md
  Appended a full Task 3.4 runbook for Swagger-based RAG validation, including exact request/response shape checks and behavior toggles for reasoning, sources, and strategy. Added operational notes for OpenRouter rate limits and recall tuning (`score_threshold`/`top_k`) when context grounding appears too strict.

What's now possible: Phase 3 RAG engine is fully complete. A single POST /query/rag call now executes the entire pipeline — hybrid retrieval → reranking → context packing → grounded LLM generation with inline citations. Phase 4 Knowledge Graph layer can now begin.

## Task 4.1 - Graph Query Module

- [created] graph/query_models.py
  Added typed graph-query contracts for hop depth, entity nodes, relation edges, graph paths, lookup/traversal results, and API request/response payloads. These models standardize graph output for visualization and downstream RAG fusion in later tasks.

- [created] graph/cypher_builder.py
  Added a centralized parameterized Cypher builder for entity lookup, direct relations, traversal, shortest-path connection, typed entity listing, partial search, and graph stats. Query construction now avoids direct user-input interpolation and returns `(cypher, params)` pairs for safer execution.

- [modified] graph/models.py
  Added `GraphQueryError` to provide explicit operation-level failure context for Neo4j query operations. This enables consistent error propagation from store layer to API layer with actionable diagnostics.

- [modified] graph/neo4j_store.py
  Extended `Neo4jStore` with typed query methods: `lookup_entity`, `traverse`, `find_connection`, `search_entities`, `get_entities_by_type`, and `get_graph_stats`. All query methods now run via session context managers, map Neo4j records into Pydantic models, deduplicate traversal nodes/edges, and wrap failures with `GraphQueryError`.

- [modified] api/routes/graph.py
  Replaced placeholder route with production endpoints for entity lookup, traversal search, shortest connection, entity list/search, and graph stats. Endpoints now enforce request validation, map missing resources to `404`, and surface graph backend issues with structured `503` errors.

- [modified] graph/__init__.py
  Updated exports to include the new cypher builder, graph query models, and `GraphQueryError` alongside existing extraction/store primitives. This keeps graph package imports cohesive for both API and service layers.

- [created] tests/test_graph_query.py
  Added unit tests for Cypher builder safety/depth behavior and store missing-entity handling with mocked driver/session responses. Added integration tests for lookup, traversal, shortest-path, partial search, stats, and graph endpoints, with graceful skips when Neo4j is configured as placeholder or unreachable.

- [modified] Testing-Guide.md
  Appended a complete Task 4.1 runbook covering graph stats checks, entity lookup, one-hop/two-hop traversal, connection lookup, entity search, and pytest execution. Included direct Neo4j Cypher verification queries and operational warnings for Aura wake-up and traversal cost.

What's now possible: the knowledge graph is now fully queryable — entity lookup, multi-hop traversal, shortest path, and partial search are all live. Task 4.2 will add NL-to-Cypher translation so the agent can query the graph from natural language without knowing entity names upfront.

## Task 4.2 - NL-to-Graph Query Translator

- [created] graph/nl_translator.py
  Added the NL translation engine that classifies user intent with OpenRouter, parses strict JSON intent payloads, and falls back safely on parse failures. It now performs entity disambiguation against Neo4j (exact, title-case, partial search) and executes intent-specific graph operations with timing telemetry.

- [modified] graph/query_models.py
  Added `NLGraphRequest` and `NLGraphResponse` contracts to standardize natural-language graph query request parameters and response structure. The response model now includes confidence, reasoning, resolved/unresolved entities, executed Cypher text, and execution timing fields.

- [modified] api/routes/graph.py
  Added `POST /graph/nl-query` and `GET /graph/nl-query` convenience wrapper endpoints using the shared translator execution flow. Route logic now serializes heterogeneous result types into a stable JSON envelope and maps graph query failures to structured `400` responses.

- [modified] graph/__init__.py
  Updated graph package exports to include NL translator models, translator service, and new NL request/response contracts. This keeps package-level imports cohesive for API handlers and downstream orchestration modules.

- [created] tests/test_nl_translator.py
  Added comprehensive unit coverage for intent classification, parse fallback behavior, disambiguation strategies, and intent-to-store routing. Added guarded integration tests for live translator execution and NL endpoints, including lowercase disambiguation and endpoint response-shape validation.

- [modified] Testing-Guide.md
  Appended Task 4.2 runbook covering NL GET/POST query flow, response contract verification, disambiguation checks, unresolved-entity behavior, and test execution commands. Included operational warnings for low-confidence classifications and corpus-size effects on doc_count-based disambiguation.

What's now possible: any natural language question is now routed to the correct graph query automatically — no Cypher knowledge required. Task 4.3 will fuse these graph results with RAG chunks into a single unified context for the LLM.

## Task 4.3 - Graph + RAG Fusion

- [created] rag/fusion_context.py
  Added graph-to-text serialization for entity lookup, traversal outputs, and connection paths, plus generic graph result dispatching. Introduced `ContextFuser` and `FusedContext` to merge graph and RAG context under configurable budgets with explicit fusion strategy reporting (`rag_only`, `graph_only`, `fused`, `empty`).

- [created] rag/fusion_pipeline.py
  Added a full fusion orchestration pipeline that runs document retrieval/rerank and NL graph retrieval concurrently, fuses both contexts, and generates a grounded answer with a dedicated fusion system prompt. The pipeline now returns timing breakdowns, strategy metadata, graph intent confidence, resolved/unresolved entities, and graph usage counts.

- [modified] rag/models.py
  Added `FuserConfig` to define fusion-level context budgets and graph ordering behavior in a typed reusable model. This provides a shared config contract across fusion modules and keeps budget validation centralized.

- [modified] api/routes/query.py
  Added `POST /api/v1/query/fusion` endpoint, including completed-doc validation for filtered doc_ids before pipeline execution. Updated query root metadata to advertise `/fusion` as an available endpoint.

- [modified] rag/__init__.py
  Expanded RAG package exports to include fusion context/pipeline classes, request/response models, and singleton accessors. This keeps fusion capabilities first-class and importable through the existing package surface.

- [created] tests/test_fusion_context.py
  Added focused unit tests for graph serialization, fusion strategy selection, context header placement, and strict budget enforcement. These tests lock in deterministic behavior for how graph and document context are composed.

- [created] tests/test_fusion_pipeline.py
  Added unit tests for concurrency behavior, graph-toggle routing, fallback resilience when one retrieval branch fails, timing fields, and response metadata completeness. Added integration tests that validate endpoint-level fusion behavior, graph-first ordering effect, and run-graph toggling.

- [modified] Testing-Guide.md
  Appended a complete Task 4.3 runbook with Swagger flows for fused queries, rag-vs-fusion comparison, graph toggles, context-order checks, expected response shape, and operational troubleshooting notes. Added dedicated pytest commands for unit and integration validation of the fusion layer.

What's now possible: the system now answers questions by simultaneously drawing from vector-embedded document chunks AND structured knowledge graph relationships — producing answers that are both semantically grounded and relationally aware. Task 4.4 adds the explore endpoints and Task 4.5 is the last graph task before Phase 5 MCP tools begin.

## Task 4.4 - Graph & Explore Endpoints

- [created] graph/viz_models.py
  Added visualization-first models (`VizNode`, `VizEdge`, `VizGraph`) and endpoint contracts (`ExploreRequest`, `ExploreResponse`, `GraphOverview`) that are directly consumable by graph UIs. These contracts standardize node/edge identity, labels, and layout hints so frontend graph rendering requires zero schema translation.

- [created] graph/viz_builder.py
  Added conversion logic from graph domain models into deduplicated viz payloads for traversal, entity lookup, path views, and overview sampling. The builder now includes type-count aggregation and graph sampling helpers used by overview endpoints and query-router graph responses.

- [modified] api/routes/graph.py
  Added rich exploration endpoints: `POST /graph/explore`, `GET /graph/explore/{entity_name}`, `GET /graph/overview`, and `GET /graph/path-viz`. These routes now return visualization-ready graphs, include cypher/traversal metadata where applicable, and expose overview/top-entity entry points for Phase 8 frontend graph bootstrapping.

- [modified] api/routes/query.py
  Added `POST /query/graph` with typed request/response contracts to execute NL graph intent routing from the query router. Endpoint supports optional viz graph return (`return_viz`) and optional graph-only answer generation (`answer_query`) using serialized graph context plus existing LLM generator.

- [modified] graph/__init__.py
  Expanded public graph package exports to include viz models and `VizBuilder` helpers. This keeps visualization contracts first-class and import-consistent across routes, tests, and future frontend integration modules.

- [created] tests/test_viz_builder.py
  Added unit tests for node/edge mapping, deduplication, label truncation, layout hints, path ordering, edge-id formatting, entity-type counting, and empty traversal behavior. These tests enforce deterministic viz graph output semantics before frontend coupling begins.

- [created] tests/test_graph_explore.py
  Added endpoint tests for explore, overview, path visualization, and query-router graph behavior with/without viz and answer generation. Added integration scenarios (guarded/skippable) for live Neo4j/OpenRouter validation of real-graph explore and end-to-end query graph routing.

- [modified] Testing-Guide.md
  Appended Task 4.4 verification playbook with overview-first entity discovery, explore/path test flows, query-router graph checks, expected `VizGraph` JSON shape, and test commands. Added practical warnings for layout hints, overview cost on large graphs, and URL encoding requirements.

What's now possible: Phase 4 Knowledge Graph layer is fully complete. Every graph response is now shaped as VizGraph(nodes, edges) — Phase 8 can plug React Flow or D3 directly into these endpoints with zero transformation. Phase 5 MCP Tool Layer begins next.

## Task 5.1 — MCP Tool Base Class & Registry

- [created] tools/exceptions.py
  Added three domain exceptions — `ToolNotFoundError`, `ToolValidationError`, and `ToolExecutionError` — each carrying `tool_name` as a typed attribute alongside the human-readable message. These give Phase 6 orchestration code structured error context without parsing strings.

- [created] tools/base.py
  Added `ToolParameter`, `ToolSchema`, `ToolResult`, and the abstract `BaseTool` class that all ARIA MCP tools inherit from. `ToolSchema.to_openai_tool()` converts any tool to the OpenAI/Anthropic function-calling wire format; `BaseTool.safe_execute()` is the single public entry point that runs input validation, default injection, execute(), and unhandled-exception catching before logging every outcome.

- [created] tools/registry.py
  Added `ToolRegistry` — a dict-backed registry with `register()`, `unregister()`, `get()`, `list_tools()`, `to_openai_tools()`, and `execute()`. Exposed `get_registry()` as an `@lru_cache` singleton so the Phase 6 agent and startup code share one instance. `execute()` is the sole dispatch point: it calls `safe_execute()` and returns a `ToolResult(success=False)` for unknown tools rather than raising.

- [created] tools/example_tool.py
  Added `EchoTool` — a zero-dependency tool that echoes `message * repeat`. It exists exclusively to validate the base class and registry contract end-to-end without requiring any credentials or network access.

- [modified] main.py
  Added registry initialization to the lifespan startup block: imports `get_registry` and `EchoTool`, registers the echo tool, and logs `tool_count` at INFO level. This is the placeholder hook where Tasks 5.2–5.4 will register their tools.

- [modified] api/routes/chat.py
  Replaced the single-line placeholder with two live endpoints: `GET /chat/tools` returns all registered tool schemas for agent inspection, and `POST /chat/tools/execute` manually dispatches any registered tool by name — returning a `ToolResult` on success and an HTTP 404 when the tool is not registered. Enables full Swagger-based tool testing before Phase 6 wires the agent.

- [created] tests/test_tool_base.py
  Added 13 unit tests covering schema shape, `to_openai_tool()` wire format, `execute()` correctness for both happy path and repeat multiplier, `validate_inputs()` for missing required params / wrong types / enum violations, and `safe_execute()` catching unhandled exceptions and injecting defaults.

- [created] tests/test_tool_registry.py
  Added 13 unit tests covering register/duplicate/unregister, get/is_registered, list_tools/to_openai_tools schema shape, execute dispatch and unknown-tool graceful error, singleton identity, and tool_count accuracy. Each test uses a fresh `ToolRegistry()` fixture to avoid singleton state bleed.

What's now possible: any new tool in Phase 5 just needs to extend `BaseTool`, implement four properties (`name`, `description`, `parameters`, `execute`), and call `registry.register()` at startup — the Phase 6 agent picks it up automatically via `registry.to_openai_tools()` for LLM tool-use prompts and `registry.execute()` for dispatch. No other wiring required.

## Task 5.2 — Web Search Tool

- [created] tools/web_search.py
  Added `WebSearchResult` and `WebSearchResponse` Pydantic models, plus `WebSearchTool` — a `BaseTool` subclass that calls Tavily as the primary provider and automatically falls back to Serper on any `ToolExecutionError`. The tool checks for configured keys at `execute()` time and returns a `ToolResult(success=False)` with a human-readable message when neither key is present, so the registry and `/chat/tools` endpoint remain fully functional even without credentials.

- [modified] core/config.py
  Added two optional `str | None` fields — `TAVILY_API_KEY` and `SERPER_API_KEY` — with `None` defaults. No validators are attached; missing-key handling is intentionally delegated to the tool itself so the app always starts cleanly regardless of which search keys are configured.

- [modified] .env.example
  Appended a `Web Search` section with commented instructions and placeholder values for both keys, including links to the respective API dashboards. This gives developers a single place to configure search credentials.

- [modified] main.py
  Added `WebSearchTool` import and `registry.register(WebSearchTool())` in the lifespan startup block alongside `EchoTool`. Tool count logged at startup now reflects both registered tools.

- [created] tests/test_web_search.py
  Added 18 unit tests covering schema shape, enum validation, graceful no-key error, Tavily success path, full field mapping for both providers, `max_results` clamping to 10, `include_answer` forwarding, Tavily→Serper fallback, Serper-only routing, both-providers-fail error, `metadata` contract, and registry/OpenAI-format integration checks. All unit tests mock `httpx.AsyncClient` — zero real network calls. Two `@pytest.mark.integration` tests run live queries when the respective API keys are present in the environment.

What's now possible: the Phase 6 agent can call `registry.execute("web_search", query="...")` to fetch live web results from Tavily with silent Serper fallback — no agent-level error handling required for provider failures. Tasks 5.3 and 5.4 follow the same pattern (extend `BaseTool`, check key at execute time, register at startup) to add Gmail/Calendar and GitHub tools.

## Task 5.3 — Gmail & Calendar MCP Tools

- [added] core/config.py
  Added five optional Google OAuth2 fields: GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI, GOOGLE_ACCESS_TOKEN, and GOOGLE_REFRESH_TOKEN. All are optional so the app still starts without them. They are consumed by GoogleTokenManager at runtime.

- [created] tools/google_auth.py
  Added GoogleTokenManager — a singleton that holds OAuth2 credentials, auto-refreshes expired access tokens via the refresh_token grant, builds the consent URL, and exchanges authorization codes for tokens. Shared by both GmailTool and GoogleCalendarTool to avoid duplicated auth logic.

- [created] tools/gmail_tool.py
  Added GmailTool (name: gmail_search) which searches a user's Gmail inbox using the Gmail REST API. Supports Gmail query syntax, label filtering, max_results clamping to 25, and optional full body decoding with base64 handling. Detail fetches run concurrently via asyncio.gather with a semaphore(5) cap. Returns graceful ToolResult error if credentials are missing.

- [created] tools/calendar_tool.py
  Added GoogleCalendarTool (name: google_calendar) which fetches events from Google Calendar within a configurable time range. Defaults to the next 7 days from primary calendar. Extracts Google Meet links from conferenceData, maps attendee emails, and handles 401 responses with a single token refresh retry. Returns graceful ToolResult error if credentials are missing.

- [created] api/routes/auth.py
  Added three endpoints under /auth: GET /auth/google returns the OAuth2 consent URL (or redirects with ?redirect=true), GET /auth/google/callback exchanges the authorization code and returns tokens for the developer to copy to .env, and GET /auth/status reports whether Google is configured and both tools are ready. Registered in api/routes/__init__.py.

- [modified] api/routes/__init__.py
  Imported and registered auth_router so /auth/* endpoints are accessible under /api/v1/auth/. Follows the same pattern as existing ingest, query, chat, and graph routers.

- [modified] main.py
  Added GmailTool and GoogleCalendarTool registration in the lifespan startup block. Both tools register even without credentials — the tools themselves return graceful errors when called without configuration.

- [modified] .env.example
  Added a documented Google OAuth2 section with GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI, GOOGLE_ACCESS_TOKEN, and GOOGLE_REFRESH_TOKEN. Includes step-by-step comments guiding developers through the OAuth consent flow.

- [modified] requirements.txt
  Added google-auth and google-auth-oauthlib to support Google API credential handling. These are lightweight additions that do not affect existing tool behavior.

- [created] tests/test_gmail_tool.py
  Added 10 unit tests covering schema validation, unconfigured graceful error, successful search result mapping, subject/sender parsing, max_results clamping to 25, fetch_body format selection (metadata vs full), concurrent detail fetching, and registry registration. All HTTP calls are mocked.

- [created] tests/test_calendar_tool.py
  Added 10 unit tests covering schema validation, unconfigured graceful error, successful event fetch, title/attendee mapping, 7-day default time range, max_results clamping to 50, search_query passthrough, 401 error handling, and registry registration. All HTTP calls are mocked.

- [created] tests/test_google_auth.py
  Added 14 unit tests for GoogleTokenManager: is_configured with all missing-field variants, cached token path (no HTTP call), expired token refresh, refresh failure raising ToolExecutionError, auth URL scope inclusion, and exchange_code success/failure paths. Also includes 3 integration tests guarded by @pytest.mark.integration.

**What's now possible:** The agent can now read the user's Gmail inbox and Google Calendar in response to natural language questions — "What unread emails do I have from my manager?" or "What meetings do I have this week?" are now fully answerable. Task 5.4 adds GitHub as the final MCP tool before Phase 6 agent orchestration begins.

## Task 5.4 -- GitHub Tool & Custom Tool Template

- [modified] core/config.py
  Added GITHUB_TOKEN (optional PAT) and GITHUB_API_BASE (defaults to https://api.github.com). Both fields are optional so the app starts without them. GITHUB_API_BASE is configurable for GitHub Enterprise deployments.

- [created] tools/github_tool.py
  Added GitHubTool (name: github_search) supporting four search types: repos, issues, prs, and code. Unauthenticated requests work for repos/issues/prs with a logged warning; code search requires a token. Returns GitHubRepo or GitHubIssue models depending on search type, with 403 and 422 errors mapped to helpful human-readable messages.

- [modified] main.py
  Added GitHubTool registration in the lifespan startup block alongside the four existing tools. Tool registers even without a token -- the graceful no-token path is handled inside execute().

- [modified] .env.example
  Added GitHub section with GITHUB_TOKEN and GITHUB_API_BASE, including comments explaining required token scopes and unauthenticated rate limits.

- [created] tools/TOOL_TEMPLATE.py
  Added a fully commented plug-in template with step-by-step instructions, all required BaseTool abstractions filled with real working examples, and explicit rules covering naming, credential checking, error handling, and testing. Any new tool can be added in under 10 minutes by copying and customizing this file.

- [created] tools/TOOLS_REGISTRY.md
  Added a living registry document listing all 5 registered tools, their required credentials, auth patterns, and rate limits. Includes the 6-step checklist for adding future tools and design rules shared across the tool layer.

- [created] tests/test_github_tool.py
  Added 16 unit tests covering schema validation, search type enum, repo/issue field mapping, PR query augmentation (is:pr appended), code search token requirement, max_results clamping to 30, unauthenticated header omission, 403 rate-limit error, 422 invalid-query error, registry registration, and openai tool list inclusion. All HTTP calls mocked. Three integration tests gated behind @pytest.mark.integration.

**What's now possible:** Phase 5 MCP Tool Layer is fully complete -- 5 tools registered (echo, web_search, gmail_search, google_calendar, github_search), all accessible via registry.execute(). The TOOL_TEMPLATE.py and TOOLS_REGISTRY.md mean any future tool takes under 10 minutes to add. Phase 6 orchestration agent begins next -- it will call registry.to_openai_tools() to expose all tools to the LLM and registry.execute() to run them.

---

## Task 6.1 — Agent Core with Tool-Use Loop

- [created] agent/models.py
  Added Pydantic v2 models for the agent system: AgentRequest (query, session_id, max_iterations, tools_override), AgentResponse (answer, steps, tool_calls_made, iterations), AgentStep (iteration, thought, tool_name, tool_input, tool_result, was_final), and ToolCallRecord (flat audit record). These models define the contract between the API endpoint and the agent loop.

- [created] agent/tool_definitions.py
  Defined three internal tools in static OpenAI function-call format: rag_search (semantic + hybrid RAG retrieval), graph_query (Neo4j NL translation), and fusion_search (concurrent RAG + graph). These are NOT in the MCP ToolRegistry because they need request-scoped pipeline handles. Includes INTERNAL_TOOL_NAMES set for routing and get_internal_tool_descriptions() for the /agent/tools endpoint.

- [created] agent/system_prompt.py
  Contains the AGENT_SYSTEM_PROMPT instructing the LLM to think step-by-step, choose the right tool per question type, never fabricate, and cite contributing tools. build_system_prompt() injects the available tool name list into the prompt dynamically.

- [created] agent/executor.py
  InternalToolExecutor routes rag_search → SemanticSearcher.retrieve_and_rerank() + ContextPacker, graph_query → NLGraphTranslator.execute(), and fusion_search → FusionPipeline.run(). All outputs are serialized to plain-text strings the LLM can consume. Errors are caught and returned as ToolResult(success=False) — never raised.

- [created] agent/core.py
  ARIAAgent implements the full tool-use loop: builds combined tool list (internal + MCP), sends to LLM with tools= parameter, dispatches tool_calls to InternalToolExecutor or ToolRegistry based on tool name, appends tool-role messages, and loops until no tool_calls or max_iterations. Preserves reasoning_details in message history. get_agent() provides a singleton. Hard stop at max_iterations appends a note to the answer.

- [modified] api/routes/chat.py
  Added two new endpoints: GET /api/v1/chat/agent/tools (lists all tools the agent sees — internal + MCP, names + descriptions) and POST /api/v1/chat/agent (accepts AgentRequest, runs ARIAAgent.run(), returns AgentResponse). Existing /tools and /tools/execute endpoints unchanged.

- [modified] main.py
  Added agent singleton initialization in the lifespan startup block (get_agent() call) so the agent is ready before the first request.

- [created] tests/test_agent.py
  Added 23 unit tests covering: model defaults and shapes (5), tool definitions (4), system prompt construction (2), InternalToolExecutor routing for all 3 internal tools + error handling (5), and ARIAAgent loop behavior — direct answer, single tool call, max_iterations guard, tools_override filtering, reasoning_details preservation, tool error recovery, and MCP tool routing (7). All tests mock the LLM and use canned responses.

**What's now possible:** The ARIA agent can accept any natural-language question, autonomously decide which tools to call (RAG search, graph query, fusion, web search, Gmail, Calendar, GitHub), execute them in a loop, and produce a grounded answer with full step-by-step traceability. The agent is accessible at POST /api/v1/chat/agent and its available tools at GET /api/v1/chat/agent/tools.
