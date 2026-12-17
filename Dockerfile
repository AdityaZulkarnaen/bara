# Bara pipeline image: ingest code, dbt project and Dagster (webserver + daemon).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    DAGSTER_HOME=/opt/dagster/home

WORKDIR /app

# Dependencies first, for layer caching.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project

COPY src ./src
COPY transform ./transform
COPY scripts ./scripts
RUN uv sync --locked --no-dev

# dbt packages + manifest at build time (parse does not connect; the password is a dummy).
RUN cd transform \
    && POSTGRES_PASSWORD=parse-only dbt deps --profiles-dir . \
    && POSTGRES_PASSWORD=parse-only dbt parse --profiles-dir .

COPY docker/dagster/dagster.yaml /opt/dagster/home/dagster.yaml
COPY docker/dagster/workspace.yaml /app/workspace.yaml

EXPOSE 3000
