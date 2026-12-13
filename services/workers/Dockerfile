# Multi-stage production Dockerfile for Footnote Worker & Dedicated Scheduler
# Build from repository root:
#   docker build -f services/workers/Dockerfile -t footnote-workers:latest .
#
# Run queue consumer (horizontally scalable):
#   arq services.workers.app.worker.WorkerExecutionSettings
# Run dedicated daily collection & sync scheduler (single replica):
#   python -m services.workers.app.scheduler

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
    ENVIRONMENT="production"

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1001 footnote \
    && useradd --uid 1001 --gid footnote --shell /bin/false --create-home footnote

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY services ./services
COPY packages ./packages

RUN mkdir -p /app/.footnote-data && chown -R footnote:footnote /app

USER footnote

STOPSIGNAL SIGTERM

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-m", "services.workers.app.scheduler", "--healthcheck"]

CMD ["arq", "services.workers.app.worker.WorkerExecutionSettings"]
