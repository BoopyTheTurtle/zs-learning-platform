FROM python:3.11-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations
EXPOSE 8001
# Apply this service's migrations, seed the demo users (idempotent), then serve.
# A failed migration or seed stops the container.
CMD ["sh", "-c", "uv run --no-dev alembic upgrade head && uv run --no-dev python -m app.seed && exec uv run --no-dev uvicorn app.main:app --host 0.0.0.0 --port 8001"]
