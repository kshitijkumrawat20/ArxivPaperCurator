# arXiv Paper Curator

Discover arXiv research, prepare selected papers, search indexed content, and generate evidence-grounded answers and structured briefs. The repository includes a FastAPI backend, a Next.js web workspace, Airflow ingestion DAGs, and Docker Compose infrastructure.

## Core capabilities

- **Metadata discovery:** BM25 search over paper titles, abstracts, authors, categories, and publication dates.
- **Project-to-Paper Match:** ranks metadata candidates against a project description, technologies, and research interests; returns textual match signals.
- **Research Radar:** searches recent metadata for multiple topics and combines rankings with Reciprocal Rank Fusion (RRF, `k=60`).
- **Hybrid Search:** BM25 plus Jina dense embeddings over the chunk index; embedding failure can fall back to BM25.
- **Traditional RAG:** retrieves paper chunks, generates a grounded answer, and supports exact-response Redis caching.
- **LangGraph Agentic RAG:** validates scope, retrieves and grades evidence, can rewrite queries, and returns reasoning steps.
- **Streaming RAG:** streams metadata, answer chunks, and a completion event using `data:` frames.
- **On-demand PDF preparation:** downloads and parses one selected paper with Docling, persists parsed content, then indexes its chunks.
- **Paper-scoped Q&A and Deep Dive:** keeps retrieval within one exact arXiv paper/version; Deep Dive returns a structured, evidence-referenced brief.
- **Paper Intelligence:** automatic and on-demand 30-second triage, code/benchmark discovery, reproducibility details, and equation/symbol explanations cached in PostgreSQL.
- **Observability and optional integrations:** Langfuse traces, Airflow UI, OpenSearch Dashboards, optional Ollama and Telegram.
- **Research workspace:** Next.js frontend for discovery, project matching, global RAG, and paper workbench workflows.
- **Personal workspace:** optional Clerk authentication, PostgreSQL-backed user-scoped saved papers/projects, and 10 daily research credits for authenticated generation workflows.

## Architecture

```mermaid
flowchart LR
    Browser[Next.js research workspace] --> API[FastAPI]
    Browser --> Clerk[Clerk Auth]
    Clerk -. RS256 JWKS .-> API
    Arxiv[arXiv API and PDFs] --> Airflow[Airflow 2.10.3 ingestion DAG]
    Airflow --> Docling[Docling PDF parser]
    Docling --> PG[(PostgreSQL 16<br/>paper records)]
    Airflow --> PG
    Airflow --> OS
    PG --> API
    API --> PG
    API --> OS[(OpenSearch 2.19<br/>chunks index + metadata index)]
    API --> Redis[(Redis 7<br/>response cache)]
    API --> Jina[Jina embeddings API]
    Jina --> OS
    API --> Generation[Amazon Bedrock / Gemini / Ollama]
    API --> Ollama[Ollama 0.11.2<br/>optional Compose profile]
    API --> LF[Langfuse server v3<br/>observability]
    LF --> LFDB[(Langfuse PostgreSQL 17)]
    LF --> LFCH[(ClickHouse 24.8)]
    LF --> LFR[(Langfuse Redis 7)]
    LF --> S3[RustFS object storage]
```

The chunk index is used for BM25/vector/hybrid retrieval; the separate metadata index supports discovery, Project Match, and Radar without embedding or generation. Airflow’s `arxiv_paper_ingestion` DAG runs weekdays at 06:00 UTC and can also be triggered manually.

## Technology stack

Versions below are the declared project constraints or Compose image tags—not claims that every dependency is pinned to one patch release. See `uv.lock` for the Python lock resolution.

| Component | Version declared in project / Compose |
|---|---|
| Frontend | Next.js `^16.5.0`, React `^19.3.1`, TypeScript `^5.9.0`, Tailwind CSS `^4.1.0` |
| Frontend authentication | Clerk `@clerk/nextjs` |
| API Python | `>=3.13`; API image uses Python 3.13 |
| Airflow container | Apache Airflow `2.10.3`, Python 3.12 |
| Apache Airflow package constraint in `pyproject.toml` | `>=3.2.2` (separate from the Compose Airflow 2.10.3 image) |
| FastAPI | `>=0.138.0` |
| JWT validation | PyJWT with cryptography support; RS256 via Clerk JWKS |
| Pydantic Settings | `>=2.14.2` |
| SQLAlchemy | `>=1.4.36,<3.0.0` |
| Docling | `>=2.108.0` |
| OpenSearch Python client | `>=3.2.0`; server image `2.19.0` |
| PostgreSQL | Application `16-alpine`; Langfuse database `17` |
| Redis | Application `7-alpine`; Langfuse Redis image `7` |
| LangChain / LangGraph | `langchain>=1.4.3`, `langchain-core>=1.6.3`, `langgraph>=1.2.11` |
| Gemini / Ollama adapters | `langchain-google-genai>=4.0.0`; `langchain-ollama>=1.1.0` |
| LLM providers | Amazon Bedrock Converse by default; Gemini API; optional Compose image `ollama/ollama:0.11.2` |
| Jina embeddings | `jina-embeddings-v3`, 1024 dimensions (external API) |
| Langfuse | Python SDK `>=4.14.1`; self-hosted web and worker image tag `3` |
| ClickHouse | `24.8-alpine` |
| OpenSearch Dashboards | `2.19.0` |
| Pytest | `>=9.1.1` |

## Quickstart and Docker Compose

Requirements: Docker Compose, Node.js `>=20.9` and npm for the frontend, AWS credentials with Bedrock access for the default LLM provider, and a Jina API key for hybrid embeddings. Ollama, Airflow, OpenSearch Dashboards, and self-hosted Langfuse are opt-in profiles.

1. Copy the environment template and edit it:

   ```powershell
   Copy-Item .env.example .env
   ```

   Configure an EC2 IAM role or standard AWS credentials, set `AWS_DEFAULT_REGION=us-east-1` and configure `JINA_API_KEY`. To add browser origins, set comma-separated values in `CORS_ORIGINS`; `http://localhost:3000` and `http://127.0.0.1:3000` are always allowed. For Docker-internal Langfuse access, configure:

   ```dotenv
   LANGFUSE__HOST=http://langfuse-web:3000
   ```

   For authenticated saved state and daily credits, copy `frontend/.env.example` to `frontend/.env.local` and set `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` and `CLERK_SECRET_KEY` from the selected Clerk application (`app_3N2zgWQ9VGf39tuwkejlqIyT03S`). Set `CLERK_JWKS_URL` in the backend `.env` to that instance's `https://<clerk-frontend-api>/.well-known/jwks.json` endpoint. User profiles, saved papers, saved projects, and paper records remain in the configured self-hosted PostgreSQL database.

   If enabling self-hosted Langfuse, set `LANGFUSE__ENABLED=true` and supply non-placeholder values for its Compose secrets (`LANGFUSE_NEXTAUTH_SECRET`, `LANGFUSE_SALT`, `LANGFUSE_ENCRYPTION_KEY`, `LANGFUSE_REDIS_PASSWORD`, `LANGFUSE_MINIO_ACCESS_KEY`, and `LANGFUSE_MINIO_SECRET_KEY`). Do not commit `.env` or expose this development stack publicly.

2. Build and start the lean default stack (`api`, `postgres`, `opensearch`, and `redis`):

   ```sh
   docker compose up -d --build
   docker compose ps
   ```

3. Check API readiness:

   - API health: <http://localhost:8000/api/v1/health>
   - Swagger UI: <http://localhost:8000/docs>

   Start the frontend in another terminal:

   ```sh
   cd frontend
   npm ci
   npm run dev
   ```

   It defaults to `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`; copy `frontend/.env.example` to `frontend/.env.local` to override it.

   Discovery remains usable without signing in. Authenticated users receive 10 daily credits, reset 24 hours after provisioning or the previous reset; one credit is charged by authenticated `prepare`, `deep-dive`, and `ask-agentic` requests. Profile and saved-workspace endpoints require a valid Clerk session token.

4. Enable Airflow when you want to ingest papers, then trigger and monitor the DAG:

   ```sh
   docker compose --profile airflow up -d --build
   docker compose exec airflow airflow dags trigger arxiv_paper_ingestion
   docker compose exec airflow airflow dags list-runs -d arxiv_paper_ingestion
   docker compose logs -f airflow
   ```

   Airflow is available at <http://localhost:8080>. Its entrypoint creates a development `admin` user with password `admin`; do not use these credentials for a publicly exposed deployment. The DAG sets up the indices, fetches papers for the previous day, processes PDFs according to `ARXIV__PROCESS_PDFS`, indexes metadata and chunks, then generates a report. Scheduled runs are Monday–Friday at 06:00 UTC.

   OpenSearch Dashboards can be enabled separately with `docker compose --profile opensearch-dashboards up -d`; it is available at <http://localhost:5601>.

### Metadata-first corpus backfill

For a broad metadata/abstract corpus without downloading PDFs, run the resumable CLI from the repository root:

```sh
python -m tools.backfill_metadata --categories cs.AI,cs.LG,cs.CL,cs.CV,stat.ML --from-date 20250101 --to-date 20251231 --max-papers 1000 --batch-size 100 --checkpoint-file .data/metadata_backfill_checkpoint.json
```

The tool stores metadata in PostgreSQL and upserts the metadata index and stable-ID abstract chunks. It saves the checkpoint only after each batch is indexed; re-running the same command resumes safely. Omit date filters and `--max-papers` to continue through the full matching corpus. Use the same `--categories` and dates when resuming. For the scheduled Airflow DAG, set `ARXIV__SEARCH_CATEGORIES=cs.AI,cs.LG,cs.CL,cs.CV,stat.ML` in `.env`; this overrides the legacy `ARXIV__SEARCH_CATEGORY`.

### Public-pilot rate limits

Redis-backed sliding-window limits default to 15 requests per hour and IP for paper preparation/Deep Dive, and 60 per hour and IP for global ask, stream, agentic ask, and project matching. Configure `RATE_LIMIT__PAPER_MAX_REQUESTS`, `RATE_LIMIT__LLM_MAX_REQUESTS`, `RATE_LIMIT__WINDOW_SECONDS`, `RATE_LIMIT__ENABLED`, and `RATE_LIMIT__REDIS_TIMEOUT_SECONDS` in `.env`. If Redis is unavailable, the API continues with a per-process in-memory fallback; `429` responses include `Retry-After`.

5. Optional local Ollama provider:

   Select `ollama` and its model in `src/config.py`, then start the profile and fetch the configured model:

   ```sh
   docker compose --profile ollama up -d --build
   docker compose --profile ollama exec ollama ollama pull qwen2.5-coder:1.5b
   ```

   To enable the self-hosted Langfuse services, use `docker compose --profile self-hosted-langfuse up -d`; Langfuse is available at <http://localhost:3001>.

### Tests and live-stack verification

Install the project environment and run the unit suite:

```sh
uv sync
uv run pytest tests/unit
```

For Docker E2E/API smoke verification, start the stack first, then open and run [`notebooks/week8_docker_e2e_api_tests.ipynb`](./notebooks/week8_docker_e2e_api_tests.ipynb). The notebook sends real HTTP requests to the running API; it does not start Docker. Its default base URL is `http://localhost:8000`.

Frontend production build and TypeScript validation:

```sh
cd frontend
npm ci
npm run build
```

## Published Compose ports

| Service | Host port(s) | Notes |
|---|---:|---|
| FastAPI | `8000` | API and OpenAPI docs |
| Airflow | `8080` | Web UI; `airflow` profile |
| OpenSearch | `9200`, `9600` | REST and performance analyzer |
| OpenSearch Dashboards | `5601` | Dashboard; `opensearch-dashboards` profile |
| PostgreSQL (application) | `5432` | Paper records |
| Redis (application) | `6379` | Response cache |
| Ollama | `11434` | `ollama` profile |
| Langfuse web | `3001` | Container listens on `3000`; `self-hosted-langfuse` profile |
| Langfuse worker | `3030` | `self-hosted-langfuse` profile |
| Langfuse PostgreSQL | `5433` | Container listens on `5432`; `self-hosted-langfuse` profile |
| Langfuse Redis | `6380` | Container listens on `6379`; `self-hosted-langfuse` profile |
| RustFS object storage | `19000`, `19001` | API and console; `self-hosted-langfuse` profile |

ClickHouse and the remaining Langfuse dependencies are internal to the Compose network and have no published host ports.

The default Compose launch starts only `api`, `postgres`, `opensearch`, and `redis`. Start optional infrastructure by explicitly enabling its profile.

## Project structure

```text
src/
  config.py, dependencies.py, main.py
  db/interfaces/                 database interfaces and PostgreSQL implementation
  models/                        SQLAlchemy paper, brief, insight, checkpoint, and user-workspace models
  respositories/                  database repositories (directory spelling as in source)
  routers/                        health, search, ask/stream, paper, agentic ask, user workspace
  schema/
    api/                          request/response contracts
    arxiv/, common/, database/, embeddings/, indexing/, pdf_parser/
  services/
    agents/nodes/                 LangGraph Agentic RAG
    arxiv/, cache/, embeddings/, gemini/, indexing/, langfuse/
    llm/, ollama/prompts/, opensearch/, pdf_parser/, telegram/
    metadata_discovery.py, metadata_fetcher.py, metadata_indexing.py
    metadata_index_sync.py, historical_backfill.py, paper_preparation.py
    paper_scoped_rag.py, paper_deep_dive.py, project_paper_match.py, research_radar.py
airflow/
  Dockerfile, entrypoint.sh, init_db.sql, requirements-airflow.txt
  dags/arxiv_paper_ingestion.py, dags/hello_world.py
  dags/arxiv_ingestion/{common,fetching,indexing,reporting,setup,task}.py
tests/
  api/routers/                     API tests
  integration/                     service integration tests
  unit/{schemas,services,tools}/   unit tests
  fixtures/retrieval_eval/
tools/
  capture_retrieval_snapshots.py
  prepare_relevance_review.py
  retrieval_eval.py
  backfill_metadata.py              resumable metadata-first corpus indexing
notebooks/
  week1_setup.ipynb, week2_arxiv_integration.ipynb
  week3/, week4/, week5/, week6/, week7/
  week8_docker_e2e_api_tests.ipynb
docs/
  API_REFERENCE.md                 complete backend/UI integration contract
frontend/
  src/app/                         Public home, login, Discover, Matcher, Copilot, Saved Papers, Workbench
  src/components/                  App shell, auth provider, paper cards, and shared UI
  src/lib/api.ts                   typed, session-authenticated client for the FastAPI endpoints
  package.json, tsconfig.json       Next.js, TypeScript, and Tailwind setup
```

## Backend API

See [`docs/API_REFERENCE.md`](./docs/API_REFERENCE.md) for all 20 registered routes, exact query/body validation, response shapes, error statuses, Clerk auth, daily credits, and environment settings. The live OpenAPI document is available at `/openapi.json`.

## Paper insight backfill

Set `ACTIVE_LLM_PROVIDER` and the interactive and bulk model IDs in `src/config.py`. Rebuild and restart the API and ingestion workers after changing them. The default Bedrock client uses the AWS credential chain and US Nova inference profiles. Compose defaults to `AWS_DEFAULT_REGION=us-east-1`.

From the repository root (or inside the API container), run the coverage report before generating insights:

```sh
python -m tools.backfill_paper_insights --dry-run
python -m tools.backfill_paper_insights --mode missing --limit 20 --delay 3
python -m tools.backfill_paper_insights --mode incomplete --limit 20 --delay 3
```

API startup creates the checkpoint table. Repeat the same command to resume. Each successful paper and its checkpoint commit together. Failed papers remain eligible. The summary counts missing rows, empty or incomplete benchmarks, successful writes, errors and provider-reported tokens. Empty benchmarks can be valid for theoretical papers. To intentionally repeat a completed extraction, use `--mode force --job-id <new-name>`.
