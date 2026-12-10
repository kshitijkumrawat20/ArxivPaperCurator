# Backend API Reference

Base URL in the default Compose setup: `http://localhost:8000`. The complete runtime contract is also published at `/docs` and `/openapi.json`.

This reference covers **20 runtime routes**. All request bodies are JSON except the bodyless prepare operation and DELETE operations; streaming returns `text/plain` with Server-Sent Events-style `data:` frames. Clerk bearer authentication is optional for public discovery and RAG endpoints, but is required for all `/api/v1/me` routes. Authenticated `prepare`, `deep-dive`, and `ask-agentic` calls consume one daily research credit.

## Health and system

### `GET /api/v1/health`

Checks PostgreSQL, OpenSearch, and only the configured LLM provider. It does not probe embeddings, Redis, or Docling. A degraded dependency is reported in the body; the handler still returns HTTP 200.

**Response**

```json
{
  "status": "ok",
  "version": "0.1.0",
  "environment": "development",
  "service_name": "rag_api",
  "services": {
    "database": {"status": "healthy", "message": "Database is reachable."},
    "opensearch": {"status": "healthy", "message": "Index '<index_name>' has <document_count> documents."},
    "gemini": {
      "status": "healthy",
      "message": "Gemini is configured; API connectivity is not probed by health checks"
    }
  }
}
```

`status` is `ok` or `degraded`. Each item in `services` has a string `status` and optional string `message`. The provider key is `gemini` or `ollama`, depending on configuration.

## Discovery and recommendations

### `GET /api/v1/papers/discover`

Metadata-only BM25 search. Empty `query` returns newest papers. Parameters are query-string values; `categories` may be repeated.

| Parameter | Type | Default | Validation |
|---|---|---:|---|
| `query` | string | `""` | At most 500 characters |
| `categories` | string array or omitted | `null` | No explicit item limit |
| `date_from` | date or omitted | `null` | ISO date (`YYYY-MM-DD`) |
| `date_to` | date or omitted | `null` | ISO date; must not precede `date_from` |
| `size` | integer | `10` | 1–100 |
| `offset` | integer | `0` | At least 0 |

**Response:** `query`, integer `total`, integer `size`, integer `from`, and `papers`. Each paper has `arxiv_id`, `title`, `abstract`, `authors` (string array), `categories` (string array), `published_date` (string), `pdf_url`, `source_url`, and optional numeric `score`.

**Errors:** `422` invalid query parameters/date range; `503` metadata search unavailable.

### `POST /api/v1/papers/match-project`

Metadata BM25 matching; this endpoint does not invoke embeddings, an LLM, PDF parsing, or chunk search.

**Request**

| Field | Type | Default | Validation |
|---|---|---|---|
| `project_description` | string | required | 1–2000 characters after trimming |
| `project_title` | string or `null` | `null` | At most 200 characters; trimmed |
| `technologies` | string array | `[]` | At most 20; each item 1–100 characters |
| `research_interests` | string array | `[]` | At most 20; each item 1–100 characters |
| `categories` | string array | `[]` | At most 20; each 2–32 chars, starts with a letter, then letters/digits/`.`/`-` |
| `date_from` | date or `null` | `null` | ISO date |
| `date_to` | date or `null` | `null` | ISO date; must not precede `date_from` |
| `top_k` | integer | `10` | 1–20 |

List inputs are trimmed and de-duplicated case-insensitively. Empty list entries are discarded.

**Response:** `query_context` (project title/description, technologies, interests, categories, date bounds, and generated `search_query`), `result_count`, `total_candidates`, fixed `score_semantics` (`OpenSearch metadata BM25 score; not a calibrated probability`), optional `message`, and `papers`.

Each paper has `retrieval_rank`, `arxiv_id`, `title`, `abstract_excerpt`, `authors`, `categories`, `published_date`, optional `pdf_url`, optional `source_url`, optional `search_score`, and `match_signals`. Each signal has `source_field` (`title`, `abstract`, or `categories`), `term`, and `evidence_excerpt`.

**Errors:** `422` invalid request; `429` per-IP request limit exceeded; `503` metadata search unavailable.

### `POST /api/v1/papers/radar`

Metadata-only recent-topic search; combines per-topic rankings using Reciprocal Rank Fusion with `k=60` (a ranking signal, not a probability).

**Request**

| Field | Type | Default | Validation |
|---|---|---|---|
| `topics` | string array | required | 1–8 topics; each 1–120 chars; combined normalized text at most 500 chars |
| `categories` | string array | `[]` | At most 20; same category format as Project Match |
| `lookback_days` | integer | `30` | 1–365 |
| `top_k` | integer | `10` | 1–20 |
| `per_topic_candidate_limit` | integer | `20` | 1–50 |

Topics are whitespace-normalized and de-duplicated case-insensitively; categories are trimmed and similarly de-duplicated.

**Response:** `topics`, `date_window` (`start_date`, `end_date`, `lookback_days`, and `semantics`), `categories`, `result_count`, `total_candidates`, fixed `fusion_method`, optional `message`, `warnings`, and `papers`.

Each paper has `arxiv_id`, `title`, `abstract_excerpt`, `authors`, `categories`, `published_date`, optional `pdf_url`/`source_url`, `overall_rank`, `fusion_score`, `matched_topics`, and `match_signals`. Each signal has `topic`, `source_field` (`title`, `abstract`, or `categories`), and `evidence_excerpt`. Each warning has `topic` and `message`.

**Errors:** `422` invalid request; `503` if all topic searches fail. Partial search failures are reported in `warnings`.

## Search and global RAG

### `POST /api/v1/search/`

Global OpenSearch search. `"from"` is the public JSON name for the Python field `from_`.

**Request**

| Field | Type | Default | Validation |
|---|---|---:|---|
| `query` | string | required | 1–500 characters |
| `size` | integer | `10` | 1–100 |
| `from` | integer | `0` | At least 0 |
| `categories` | string array or `null` | `null` | — |
| `latest_papers` | boolean | `false` | — |
| `use_hybrid` | boolean | `true` | — |
| `min_score` | number | `0.0` | At least 0 |

**Response:** `query`, `total`, `hits`, `size`, `from`, optional `search_mode`, and optional `error`. Each hit has `arxiv_id`, `title`, optional string `authors`, `abstract`, `published_date`, and `pdf_url`, numeric `score`, optional `highlights` object, and optional `chunk_text`, `chunk_id`, and `section_name`. `search_mode` is `hybrid` when hybrid search has an embedding, otherwise `bm25`.

**Errors:** `422` invalid request; `503` OpenSearch unavailable; `500` other search failure. Embedding failures are caught and search proceeds without the query embedding.

### `POST /api/v1/ask`

Traditional global RAG. Exact request/response matches are checked in Redis when the cache is available; hybrid embedding failures fall back to BM25.

**Request:** `query` (required string, 1–1000 chars), `top_k` (integer, default `3`, 1–10), `use_hybrid` (boolean, default `true`), `model` (optional string, default `null`, uses configured provider model), and `categories` (optional string array, default `null`).

**Response:** `query`, `answer`, `sources` (PDF URL string array), `chunks_used` (integer), and `search_mode` (string, `bm25` or `hybrid`).

**Errors:** `422` invalid request; `429` per-IP request limit exceeded; `500` request processing/generation failure.

### `POST /api/v1/ask-agentic`

Uses the same request schema as `/api/v1/ask`.

**Response:** all traditional RAG fields plus `reasoning_steps` (string array), `retrieval_attempts` (integer), and nullable `trace_id` (string; provided when a Langfuse trace is available).

**Errors:** `422` invalid request or empty query; `429` per-IP request limit exceeded; `500` agent execution failure.

### `POST /api/v1/stream`

Uses the same JSON request schema as `/api/v1/ask`. Response media type is `text/plain; charset=utf-8`; frames use the SSE-style `data: <JSON>\n\n` convention. This is not advertised with the `text/event-stream` media type.

**Events**

1. Metadata frame: `{"sources": string[], "chunks_used": integer, "search_mode": string}`.
2. Zero or more chunk frames: `{"chunk": string}`.
3. Completion frame: `{"answer": string, "done": true}`.

With an exact cache hit, the same metadata/completion formats are used and the cached answer is sent as word chunks. With no retrieved chunks, the endpoint emits `{"answer":"No relevant information found.","sources":[],"done":true}`. Stream failures after response headers are sent as `{"error": string}` frames, not a new HTTP status.

**Errors:** `422` invalid request before streaming; `429` per-IP request limit exceeded before streaming begins; generation/retrieval errors after streaming starts are represented by an error frame.

### `POST /api/v1/feedback`

**Request:** `trace_id` (required string), `score` (required number, inclusive range `-1` to `1`), optional `comments` or singular alias `comment` (string or `null`, default `null`).

**Response:** `success` (boolean) and `message` (string).

**Errors:** `422` invalid request; `503` if the tracer dependency is unavailable; `500` if score submission fails (including when the tracer exists but its Langfuse client is disabled).

## Paper-scoped workflows

### `POST /api/v1/papers/{arxiv_id}/prepare`

No JSON request body. Prepares only the exact requested arXiv ID/version: downloads a PDF if needed, parses it with Docling, saves extracted text, and indexes its chunks. Existing full text and index are reused where possible.

**Response:** `arxiv_id`, `status` (literal `"ready"`), `parsed` (boolean), `indexed` (boolean), `chunks_indexed` (integer ≥ 0), and `reused_existing_content` (boolean).

**Errors:** `404` paper not found; `422` PDF parse/extracted text failure; `429` per-IP request limit or authenticated daily credits exhausted; `502` PDF download failure; `503` parsed-content persistence or indexing failure. An indexing failure may include `parsed_content_saved`, a retry instruction, and `indexing_stats`.

### `POST /api/v1/papers/{arxiv_id}/ask`

**Request:** `query` (required string, 1–1000 chars), `top_k` (integer, default `3`, 1–10), `use_hybrid` (boolean, default `true`), and optional `model` (string or `null`, default `null`). Retrieval is constrained to the exact paper ID; embedding failure degrades to paper-scoped BM25.

**Response:** `query`, `answer`, `arxiv_id`, `source_url`, `evidence`, `chunks_used`, and `retrieval_mode` (`bm25` or `hybrid`). Each evidence item has nullable `chunk_id`, nullable integer `chunk_index`, nullable `section_title`, and `excerpt` (string).

**Errors:** `404` paper not found; `409` paper exists but its full text is not indexed; `422` invalid request; `503` paper-scoped search or generation unavailable.

### `POST /api/v1/papers/{arxiv_id}/deep-dive`

**Request:** optional `model` (string, 1–100 chars, default `null`), `top_k` (integer, default `8`, 1–10), and `use_hybrid` (boolean, default `true`). Uses retrieved excerpts from only the requested paper. The configured generation timeout defaults to 75 seconds.

**Response:** `arxiv_id`, `source_url`, `model`, `prompt_version`, `retrieval_mode` (`bm25` or `hybrid`), `chunks_used` (integer ≥ 1), `cached` (boolean), and `brief`.

`brief` contains:

- `executive_summary`, `problem_statement`, `methodology`, `experimental_results`, and `implementation_details` (strings).
- `key_contributions`, `author_stated_limitations`, `system_inferred_caveats`, and `information_gaps` (string arrays).
- `practical_engineering_takeaways` (array of `{takeaway: string, basis: "reported_fact" | "engineering_inference"}`).
- `evidence_references` (array of `{chunk_id: string, section_name: string | null, excerpt: string}`; excerpt length 1–1000).

Unavailable evidence is represented by the phrase `Unavailable from the retrieved paper evidence.` A valid stored compatible brief is returned with `cached: true`.

**Errors:** `404` paper not found; `409` paper is not prepared/indexed; `422` no usable retrieved evidence; `429` per-IP request limit or authenticated daily credits exhausted; `503` search, generation, or persistence unavailable; `504` generation timed out.

### `GET /api/v1/papers/{arxiv_id}/insights`

Returns cached Paper Intelligence enrichment for the exact paper version. Structured fields include:

- `triage`: problem, core delta, main result, and limitations.
- `code_repositories`: canonical GitHub/Hugging Face URLs, official-link signal, and optional GitHub stars/language/description.
- `benchmarks`: reported task, dataset, metric, score, and optional baseline score.
- `reproducibility_specs`: model parameters, datasets, compute hardware, and hyperparameters.
- `key_equations`: LaTeX, equation name/explanation, and symbol definitions.

Null or absent JSON fields are returned as empty objects/lists where applicable. Returns `404` when insights have not yet been generated.

### `POST /api/v1/papers/{arxiv_id}/insights/generate`

Generates and caches Paper Intelligence using the stored abstract and parsed paper text. The endpoint returns an existing cached record immediately when present. New arXiv ingestion runs this enrichment automatically; an enrichment failure does not fail paper ingestion.

**Errors:** `404` paper not found; `429` per-IP LLM request limit; `503` generation or persistence unavailable; `504` structured generation timed out.

### `GET /api/v1/papers/{arxiv_id}`

Returns a single `PaperResponse` or `404` if no record exists.

**Response fields:** UUID `id`; `arxiv_id`, `title`, `abstract`, `pdf_url`; `authors` and `categories` (string arrays); `published_date`, `created_at`, and `updated_at` (date-time strings); nullable `raw_text`; nullable `sections` and `references` (arrays of objects); nullable `parser_used`; nullable `parser_metadata` object; `pdf_processed` boolean; nullable `pdf_processing_date`.

### `GET /api/v1/papers/`

Lists stored PostgreSQL papers (the response can include large `raw_text` and parsed fields).

| Parameter | Type | Default | Validation |
|---|---|---:|---|
| `limit` | integer | `100` | 1–100 |
| `offset` | integer | `0` | At least 0 |

**Response:** `papers` (array of `PaperResponse` fields above) and integer `total`.

**Errors:** `422` invalid pagination parameters; `500` database failure.

## User workspace (Clerk Auth)

Send `Authorization: Bearer <Clerk session_token>` to all workspace routes. The API verifies RS256 signatures using the configured `CLERK_JWKS_URL` and validates the token issuer against the JWKS host. Clerk's `sub` claim (for example, `user_2...`) is the application `user_id`. The first authenticated workspace or credit-charged request provisions a profile with 10 credits and a reset timestamp 24 hours in the future. Expired balances reset to 10 on the next authenticated workspace or charge request. Profiles, saved papers, and saved projects remain stored in self-hosted PostgreSQL.

Existing PostgreSQL rows are retained, but Supabase user IDs are not automatically mapped to Clerk subjects. Relinking prior users' saved data requires a trusted Supabase-to-Clerk identity mapping; matching by email alone is not performed.

### `GET /api/v1/me`

Requires authentication. Returns the current user's profile and private workspace counts.

**Response**

```json
{
  "user_id": "user_2example",
  "email": "researcher@example.com",
  "daily_credits_remaining": 10,
  "credits_reset_at": "2026-01-02T12:00:00Z",
  "saved_papers_count": 0,
  "saved_projects_count": 0
}
```

**Errors:** `401` missing/invalid token; `503` Clerk signing keys are unavailable or `CLERK_JWKS_URL` is invalid.

### `GET /api/v1/me/saved-papers`

Requires authentication. Returns only the caller's saved papers, newest first. Each item contains `id` (UUID), `user_id`, `arxiv_id`, nullable `notes`, and `created_at`.

### `POST /api/v1/me/saved-papers`

Requires authentication. Saving an already-saved `(user_id, arxiv_id)` is idempotent.

**Request**

| Field | Type | Default | Validation |
|---|---|---|---|
| `arxiv_id` | string | required | 1–100 characters |
| `notes` | string or `null` | `null` | No explicit length bound |

Returns the saved paper record with HTTP `201`.

### `DELETE /api/v1/me/saved-papers/{arxiv_id}`

Requires authentication; the arXiv identifier is the literal path value (URL-encode it when needed). Returns HTTP `204` with no body.

**Errors:** `401` missing/invalid token; `404` the paper is not saved by this user.

### `GET /api/v1/me/projects`

Requires authentication. Returns only the caller's saved project profiles, newest first. Each record contains `id` (UUID), `user_id`, `name`, `description`, `tech_stack`, `constraints`, and `created_at`.

### `POST /api/v1/me/projects`

Requires authentication.

**Request**

| Field | Type | Default | Validation |
|---|---|---|---|
| `name` | string | required | 1–200 characters |
| `description` | string | required | 1–2000 characters |
| `tech_stack` | string array | `[]` | At most 20 entries |
| `constraints` | JSON object | `{}` | Arbitrary JSON-compatible key/value content |

Returns the saved project record with HTTP `201`.

### `DELETE /api/v1/me/projects/{project_id}`

Requires authentication; `project_id` must be a UUID. Deletes only a project owned by the caller and returns HTTP `204` with no body.

**Errors:** `401` missing/invalid token; `404` project not found for this user; `422` invalid UUID.

Authenticated `POST /api/v1/papers/{arxiv_id}/prepare`, `POST /api/v1/papers/{arxiv_id}/deep-dive`, and `POST /api/v1/ask-agentic` consume one credit per successful dependency check, including requests that later fail during generation. When no credits remain they return `429` with a `Retry-After` header and a `detail` object containing `code: "daily_credits_exhausted"`, a message, and `credits_reset_at`. Paper preparation and Deep Dive now require a valid Clerk token; missing tokens return `401` before credit handling. The separate `/ask-agentic` endpoint retains its existing unauthenticated-local behavior.

## Public portal access

The landing page, discovery, task leaderboards, paper details, cached insights, and thumbnails are publicly readable. `POST /papers/match-project`, `POST /papers/{arxiv_id}/ask`, and `POST /papers/{arxiv_id}/insights/generate` require a valid Clerk bearer token, as do paper preparation and Deep Dive. Saved-paper and saved-project routes retain their existing authentication and ownership checks.

The Next.js `src/proxy.ts` initializes Clerk without a global login redirect. The Project Match layout checks authentication on the server; Save and paper AI actions prompt for sign-in in place. The landing page fetches six recent papers from `/papers/discover` and derives distinct task and result counts from `/papers/tasks/summary`. Unavailable data is shown as unavailable, not as a zero count.

## Environment variables

Settings are defined in `src/config.py`; nested settings use double underscores. `.env.example` is a template, and Compose also injects service hostnames. The table shows the application setting names (not every Compose-internal variable).

| Variable | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `gemini` | Selects `gemini` or `ollama`. |
| `LLM_MODEL` | `gemini-3.6-flash` | Gemini model; used when Gemini is selected. |
| `GEMINI_API_KEY` | empty | Gemini credential. |
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama URL; Compose overrides to `http://ollama:11434`. |
| `OLLAMA_MODEL` | `qwen2.5-coder:1.5b` | Ollama model. |
| `OLLAMA_TIMEOUT` | `300` seconds | Ollama HTTP timeout. |
| `CORS_ORIGINS` | empty | Optional comma-separated browser origins added to the default `http://localhost:3000` and `http://127.0.0.1:3000` origins. |
| `CLERK_JWKS_URL` | empty | Clerk `https://<clerk-frontend-api>/.well-known/jwks.json` URL; empty disables optional token decoding and local unauthenticated use remains available. |
| `ARXIV__TIMEOUT_SECONDS` | `30` seconds | arXiv API request timeout. |
| `JINA_API_KEY` | placeholder | Jina embedding credential. Hybrid search needs embeddings; relevant flows can fall back to BM25. |
| `POSTGRES_DATABASE_URL` | local PostgreSQL URL | Application database; Compose sets its `postgres` service URL. |
| `OPENSEARCH__HOST` | `http://localhost:9200` | OpenSearch service; Compose sets `http://opensearch:9200`. |
| `OPENSEARCH__INDEX_NAME` | `arxiv-papers` | Shared index prefix. |
| `OPENSEARCH__CHUNK_INDEX_SUFFIX` | `chunks` | Chunk index suffix. |
| `OPENSEARCH__METADATA_INDEX_SUFFIX` | `metadata` | Metadata index suffix. |
| `OPENSEARCH__VECTOR_DIMENSION` | `1024` | Jina vector dimension. |
| `REDIS__HOST` / `REDIS__PORT` | `localhost` / `6379` | Application response cache; Compose sets host `redis`. |
| `REDIS__PASSWORD` / `REDIS__DB` | empty / `0` | Application Redis credentials/database. |
| `REDIS__TTL_HOURS` | `6` | Cache retention. |
| `LANGFUSE__ENABLED` | `true` | Enable tracing when credentials are set. |
| `LANGFUSE__HOST` | `https://localhost:3000` | Langfuse host. Set to `http://langfuse-web:3000` for Compose networking. |
| `LANGFUSE__PUBLIC_KEY` / `LANGFUSE__SECRET_KEY` | empty | Langfuse API credentials. |
| `LANGFUSE__FLUSH_AT` / `LANGFUSE__FLUSH_INTERVAL` | `15` / `1.0` | SDK flush configuration. |
| `LANGFUSE__TIMEOUT` | `30` seconds | Langfuse settings timeout field. |
| `ARXIV__MAX_RESULTS` / `ARXIV__SEARCH_CATEGORY` | `5` / `cs.AI` | Ingestion fetch limit and default category. |
| `ARXIV__SEARCH_CATEGORIES` | unset | Optional comma-separated category list overriding `ARXIV__SEARCH_CATEGORY`; daily ingestion searches all configured categories. JSON-list values are also accepted. |
| `ARXIV__PROCESS_PDFS` | `true` | Whether scheduled ingestion processes PDFs. |
| `RATE_LIMIT__ENABLED` | `true` | Enables per-IP limits on selected LLM and paper-preparation endpoints. |
| `RATE_LIMIT__WINDOW_SECONDS` | `3600` | Sliding-window duration in seconds. |
| `RATE_LIMIT__PAPER_MAX_REQUESTS` | `15` | Maximum prepare/deep-dive requests per IP and window. |
| `RATE_LIMIT__LLM_MAX_REQUESTS` | `60` | Maximum ask/stream/agentic/project-match requests per IP and window. |
| `RATE_LIMIT__REDIS_TIMEOUT_SECONDS` | `1.5` | Maximum Redis rate-limit check duration before using the local fallback. |
| `PDF_PARSER__MAX_PAGES` / `PDF_PARSER__MAX_FILE_SIZE_MB` | `50` / `50` | PDF processing bounds. |
| `CHUNKING__CHUNK_SIZE` / `CHUNKING__OVERLAP_SIZE` | `600` / `100` | Chunk sizing used for indexing. |
| `DEEP_DIVE__GENERATION_TIMEOUT_SECONDS` | `75` | Deep Dive generation timeout; accepted range is greater than 0 and at most 180 seconds. |
| `TELEGRAM__ENABLED` / `TELEGRAM__BOT_TOKEN` | `false` / empty | Optional Telegram integration. |

`src/config.py` also defines additional arXiv retry/concurrency, parser, chunking, OpenSearch, Langfuse, Redis, database-pool, and application metadata settings. Use their corresponding field names with the prefixes shown above.

Rate-limited endpoints return `429` with a JSON `detail` object containing `code: "rate_limit_exceeded"` and a message, plus a `Retry-After` header in seconds. Redis provides shared limits across API workers; when unavailable, a process-local sliding window is used, so limits are then independent per worker.

For frontend authentication, configure `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` and `CLERK_SECRET_KEY` from the selected Clerk application (`app_3N2zgWQ9VGf39tuwkejlqIyT03S`) in `frontend/.env.local`. Set the backend `CLERK_JWKS_URL` to the same Clerk instance's JWKS endpoint. Authentication does not move application persistence out of PostgreSQL.

## Metadata-first corpus backfill

`tools/backfill_metadata.py` fetches arXiv metadata without downloading PDFs, persists papers, and upserts both the paper metadata index and stable-ID title/abstract chunks. Checkpoints are written after each fully indexed batch; interrupted batches can safely be retried without duplicating database records or OpenSearch documents.

```sh
python -m tools.backfill_metadata \
  --categories cs.AI,cs.LG,cs.CL,cs.CV,stat.ML \
  --from-date 20250101 --to-date 20251231 \
  --max-papers 1000 --batch-size 100 \
  --checkpoint-file .data/metadata_backfill_checkpoint.json
```

Omit dates or `--max-papers` to continue across the full matching corpus. Reuse the same checkpoint to resume; categories and date range must match. Set `ARXIV__SEARCH_CATEGORIES` to the same comma-separated format to make the scheduled Airflow DAG ingest multiple categories.
