# syntax=docker/dockerfile:1
FROM python:3.11-slim AS builder-base
WORKDIR /build

# Node.js for frontend build
RUN apt-get update && apt-get install -y nodejs npm curl && rm -rf /var/lib/apt/lists/*

# Python deps for API
RUN pip install --no-cache-dir poetry

FROM builder-base AS api-deps
WORKDIR /app
COPY src/casegen /app/src/casegen
COPY src/engine /app/src/engine
COPY src/report /app/src/report
COPY src/api /app/src/api
COPY src/__init__.py /app/src/
COPY src/cli.py /app/src/
COPY pyproject.toml /app/
RUN poetry install --no-interaction --no-ansi --no-root

FROM python:3.11-slim
WORKDIR /app

# Install Node.js for runtime
RUN apt-get update && apt-get install -y nodejs npm curl && rm -rf /var/lib/apt/lists/*

# Copy Python deps
COPY --from=api-deps /root/.local /root/.local
ENV PATH=/root/.local/bin:$PATH

# Copy application code
COPY src/ /app/src/
COPY rules/ /app/rules/
COPY sample_data/ /app/sample_data/
COPY config.yaml /app/
COPY .env.example /app/

# Create output directories
RUN mkdir -p /app/reports /app/logs

EXPOSE 8000

CMD ["python", "-m", "src.api.main"]