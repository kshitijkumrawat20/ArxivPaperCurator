# arXiv Paper Curator

An API-first backend for discovering arXiv research, preparing selected papers, searching indexed content, and generating evidence-grounded answers and structured briefs. This repository provides the FastAPI service, Airflow ingestion DAGs, databases/search infrastructure, and a Docker Compose deployment; it does not yet include a product web UI.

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
- **Observability and optional integrations:** Langfuse traces, Airflow UI, OpenSearch Dashboards, optional Ollama and Telegram.

## Architecture

```mermaid
flowchart LR
    Arxiv[arXiv API and PDFs] --> Airflow[Airflow 2.10.3 ingestion DAG]
    Airflow --> Docling[Docling PDF parser]
    Docling --> PG[(PostgreSQL 16<br/>paper records)]
    Airflow --> PG
    Airflow --> OS
    PG --> API[FastAPI]
    API --> OS[(OpenSearch 2.19<br/>chunks index + metadata index)]
    API --> Redis[(Redis 7<br/>response cache)]
    API --> Jina[Jina embeddings API]
    Jina --> OS
    API --> Gemini[Gemini API]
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
| API Python | `>=3.13`; API image uses Python 3.13 |
| Airflow container | Apache Airflow `2.10.3`, Python 3.12 |
| Apache Airflow package constraint in `pyproject.toml` | `>=3.2.2` (separate from the Compose Airflow 2.10.3 image) |
| FastAPI | `>=0.138.0` |
| Pydantic Settings | `>=2.14.2` |
| SQLAlchemy | `>=1.4.36,<3.0.0` |
| Docling | `>=2.108.0` |
| OpenSearch Python client | `>=3.2.0`; server image `2.19.0` |
| PostgreSQL | Application `16-alpine`; Langfuse database `17` |
| Redis | Application `7-alpine`; Langfuse Redis image `7` |
| LangChain / LangGraph | `langchain>=1.4.3`, `langchain-core>=1.6.3`, `langgraph>=1.2.11` |
| Gemini / Ollama adapters | `langchain-google-genai>=4.0.0`; `langchain-ollama>=1.1.0` |
| LLM providers | Gemini API; optional Compose image `ollama/ollama:0.11.2` |
| Jina embeddings | `jina-embeddings-v3`, 1024 dimensions (external API) |
| Langfuse | Python SDK `>=4.14.1`; self-hosted web and worker image tag `3` |
| ClickHouse | `24.8-alpine` |
| OpenSearch Dashboards | `2.19.0` |
| Pytest | `>=9.1.1` |

## Quickstart and Docker Compose

Requirements: Docker Compose, a Gemini API key for the default LLM provider, and a Jina API key for hybrid embeddings. Ollama is optional.

1. Copy the environment template and edit it:

   ```powershell
   Copy-Item .env.example .env
   ```

   Set valid credentials for `GEMINI_API_KEY` and `JINA_API_KEY`. For Docker-internal Langfuse access, configure the setting using its nested name:

   ```dotenv
   LANGFUSE__HOST=http://langfuse-web:3000
   ```

   Also supply non-placeholder values for the Langfuse Compose secrets (`LANGFUSE_NEXTAUTH_SECRET`, `LANGFUSE_SALT`, `LANGFUSE_ENCRYPTION_KEY`, `LANGFUSE_REDIS_PASSWORD`, `LANGFUSE_MINIO_ACCESS_KEY`, and `LANGFUSE_MINIO_SECRET_KEY`). Do not commit `.env` or expose this development stack publicly.

2. Build and start the default stack:

   ```sh
   docker compose up -d --build
   docker compose ps
   ```

3. Check API readiness and open the local tools:

   - API health: <http://localhost:8000/api/v1/health>
   - Swagger UI: <http://localhost:8000/docs>
   - Airflow: <http://localhost:8080>
   - OpenSearch Dashboards: <http://localhost:5601>
   - Langfuse: <http://localhost:3001>

   The Airflow entrypoint creates a development `admin` user with password `admin`; do not use these credentials for a publicly exposed deployment.

4. Trigger and monitor the ingestion DAG:

   ```sh
   docker compose exec airflow airflow dags trigger arxiv_paper_ingestion
   docker compose exec airflow airflow dags list-runs -d arxiv_paper_ingestion
   docker compose logs -f airflow
   ```

   The DAG sets up the indices, fetches papers for the previous day, processes PDFs according to `ARXIV__PROCESS_PDFS`, indexes metadata and chunks, then generates a report. Scheduled runs are Monday–Friday at 06:00 UTC.

5. Optional local Ollama provider:

   Set `LLM_PROVIDER=ollama` and `OLLAMA_MODEL` in `.env`, then start the profile and fetch the configured model:

   ```sh
   docker compose --profile ollama up -d --build
   docker compose --profile ollama exec ollama ollama pull qwen2.5-coder:1.5b
   ```

### Tests and live-stack verification

Install the project environment and run the unit suite:

```sh
uv sync
uv run pytest tests/unit
```

For Docker E2E/API smoke verification, start the stack first, then open and run [`notebooks/week8_docker_e2e_api_tests.ipynb`](./notebooks/week8_docker_e2e_api_tests.ipynb). The notebook sends real HTTP requests to the running API; it does not start Docker. Its default base URL is `http://localhost:8000`.

## Published Compose ports

| Service | Host port(s) | Notes |
|---|---:|---|
| FastAPI | `8000` | API and OpenAPI docs |
| Airflow | `8080` | Web UI |
| OpenSearch | `9200`, `9600` | REST and performance analyzer |
| OpenSearch Dashboards | `5601` | Dashboard |
| PostgreSQL (application) | `5432` | Paper records |
| Redis (application) | `6379` | Response cache |
| Ollama | `11434` | Only with the `ollama` profile |
| Langfuse web | `3001` | Container listens on `3000` |
| Langfuse worker | `3030` | Worker service |
| Langfuse PostgreSQL | `5433` | Container listens on `5432` |
| Langfuse Redis | `6380` | Container listens on `6379` |
| RustFS object storage | `19000`, `19001` | API and console |

ClickHouse and the remaining Langfuse dependencies are internal to the Compose network and have no published host ports.

## Project structure

```text
src/
  config.py, dependencies.py, main.py
  db/interfaces/                 database interfaces and PostgreSQL implementation
  models/                        SQLAlchemy paper, brief, and checkpoint models
  respositories/                  database repositories (directory spelling as in source)
  routers/                        health, search, ask/stream, paper, agentic ask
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
notebooks/
  week1_setup.ipynb, week2_arxiv_integration.ipynb
  week3/, week4/, week5/, week6/, week7/
  week8_docker_e2e_api_tests.ipynb
docs/
  API_REFERENCE.md                 complete backend/UI integration contract
```

## Backend API

See [`docs/API_REFERENCE.md`](./docs/API_REFERENCE.md) for all 14 registered routes, exact query/body validation, response shapes, error statuses, and environment settings. The live OpenAPI document is available at `/openapi.json`.
