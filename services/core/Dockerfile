FROM python:3.11-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations
EXPOSE 8001
# Apply this service's migrations, seed the demo users only when CORE_SEED_DEMO=1 (idempotent;
# production sets 0), then serve. A failed migration or seed stops the container. Courses live
# in the database (ADR-0015): the start loads no file.
CMD ["sh", "-c", "uv run --no-dev alembic upgrade head && { [ \"${CORE_SEED_DEMO:-0}\" != 1 ] || uv run --no-dev python -m app.seed; } && exec uv run --no-dev uvicorn app.main:app --host 0.0.0.0 --port 8001"]
