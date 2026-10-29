FROM python:3.11-slim
# LibreOffice converts PPTX, DOCX, TXT, and HTML to PDF inside this container (DOC-11); it needs no
# network. The fonts keep Latvian diacritics from falling back to boxes: DejaVu and Noto cover
# Latvian, Liberation and Carlito stand in for Arial, Times New Roman, and Calibri, which the
# customer's decks use.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libreoffice-core libreoffice-impress libreoffice-writer \
        fonts-dejavu-core fonts-liberation fonts-noto-core fonts-crosextra-carlito \
        fonts-crosextra-caladea \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations
EXPOSE 8002
# Apply this service's migrations, then serve. A failed migration stops the container.
CMD ["sh", "-c", "uv run --no-dev alembic upgrade head && exec uv run --no-dev uvicorn app.main:app --host 0.0.0.0 --port 8002"]
