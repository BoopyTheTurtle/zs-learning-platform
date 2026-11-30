FROM python:3.11-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations
EXPOSE 8001
# Apply this service's migrations as the owner role (CORE_MIGRATION_DATABASE_URL), then drop that
# variable: the seed, the content loader, and the server run as `core_app` and never see the
# owner's connection (SEC-25). Seed the demo users only when CORE_SEED_DEMO=1 (idempotent;
# production sets 0), load the course files from /content, then serve. A failed migration or
# seed stops the container. A failed content load does not: core keeps serving the content it
# loaded before and logs the errors (ADR-0010).
CMD ["sh", "-c", "uv run --no-dev alembic upgrade head && unset CORE_MIGRATION_DATABASE_URL && { [ \"${CORE_SEED_DEMO:-0}\" != 1 ] || uv run --no-dev python -m app.seed; } && { uv run --no-dev python -m app.content_loader || echo 'content load failed; serving the content loaded before' >&2; } && exec uv run --no-dev uvicorn app.main:app --host 0.0.0.0 --port 8001"]
