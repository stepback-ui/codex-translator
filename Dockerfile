FROM node:24-alpine AS web-builder
WORKDIR /build/web
RUN corepack enable
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/server \
    APP_DB_PATH=/app/data/dictionary.sqlite3 \
    APP_FIXTURE_PATH=/app/fixtures/dictionary.fixture.json \
    APP_STATIC_DIR=/app/static
WORKDIR /app
RUN useradd --create-home --uid 10001 appuser
COPY server/requirements.txt /app/server/requirements.txt
RUN pip install --no-cache-dir -r /app/server/requirements.txt
COPY server/ /app/server/
COPY scripts/ /app/scripts/
COPY data/sources.lock.json /app/data-sources.lock.json
COPY data/fixtures/ /app/fixtures/
COPY --from=web-builder /build/web/dist/ /app/static/
RUN mkdir -p /app/data /app/downloads && chown -R appuser:appuser /app
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3)"
CMD ["python", "-m", "uvicorn", "app.main:app", "--app-dir", "/app/server", "--host", "0.0.0.0", "--port", "8000"]
