FROM ghcr.io/astral-sh/uv:python3.13-bookworm AS base

WORKDIR /app

# Copy config files
COPY pyproject.toml uv.lock ./

# Allow slower package downloads in constrained build environments (e.g. Codespaces).
ARG UV_HTTP_TIMEOUT=300
ARG UV_HTTP_RETRIES=10
ARG DOCLING_USE_REMOTE=true

# UV_COMPILE_BYTECODE for generating .pyc files -> faster application startup.
# UV_LINK_MODE=copy to silence warnings about not being able to use hard links
# since the cache and sync target are on separate file systems.
ENV UV_HTTP_TIMEOUT=${UV_HTTP_TIMEOUT} \
    UV_HTTP_RETRIES=${UV_HTTP_RETRIES} \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# Install dependencies
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=/app/uv.lock \
    --mount=type=bind,source=pyproject.toml,target=/app/pyproject.toml \
    case "$(echo "$DOCLING_USE_REMOTE" | tr '[:upper:]' '[:lower:]')" in \
        false|0|off|no|n|f) set -- --group local-docling ;; \
        *) set -- ;; \
    esac && \
    uv sync --locked --no-default-groups "$@"

# Include the maintenance CLIs and the curated manifest, without PDFs or exports.
COPY src /app/src
COPY tools/*.py /app/tools/
COPY data/arxiv_pdfs/landmark_papers.json /app/data/arxiv_pdfs/landmark_papers.json

FROM python:3.13-slim-bookworm AS final

# System libraries for PostgreSQL, OpenCV, and torchvision
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
    libpq5 \
    libxcb1 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libgomp1 \
    libglib2.0-0 \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

EXPOSE 8000

# PYTHONUNBUFFERED=1 to disable output buffering
ENV PYTHONUNBUFFERED=1
ARG VERSION=0.1.0
ENV APP_VERSION=$VERSION

WORKDIR /app

# Copy the virtual environment from the base stage
COPY --from=base /app /app

# Add virtual environment to PATH
ENV PATH="/app/.venv/bin:$PATH"

# Run the application
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"] 
