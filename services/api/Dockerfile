# Multi-stage production Dockerfile for Footnote API
# Build from repository root:
#   docker build -f services/api/Dockerfile -t footnote-api:latest .

FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY services/api/requirements.txt /tmp/requirements-api.txt
COPY services/workers/requirements.txt /tmp/requirements-workers.txt
RUN pip install --upgrade pip \
    && pip install -r /tmp/requirements-api.txt -r /tmp/requirements-workers.txt

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH="/app" \
    ENVIRONMENT="production" \
    PORT="8000"

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1001 footnote \
    && useradd --uid 1001 --gid footnote --shell /bin/false --create-home footnote

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY services ./services
COPY packages ./packages
COPY db/migrations ./db/migrations
COPY scripts/migrate.py ./scripts/migrate.py

RUN mkdir -p /app/.footnote-data && chown -R footnote:footnote /app

USER footnote

EXPOSE 8000
STOPSIGNAL SIGTERM

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).read()"]

CMD ["sh", "-c", "exec uvicorn services.api.app.main:app --host 0.0.0.0 --port ${PORT:-8000} --timeout-graceful-shutdown 30"]
