# syntax=docker/dockerfile:1
FROM node:24-bookworm-slim AS frontend
WORKDIR /build/frontend
COPY chemai-frontend/package.json chemai-frontend/package-lock.json ./
RUN npm ci
COPY chemai-frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm AS python-deps
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY chemai-backend/requirements.txt ./
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3.12-slim-bookworm AS runtime
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATABASE_URL=sqlite:////app/chemai-backend/data/chemai.db \
    OCR_STORAGE_DIR=/app/chemai-backend/data/ocr-private \
    STUDENT_STORAGE_DIR=/app/chemai-backend/data/student-private \
    AGENT_STORAGE_DIR=/app/chemai-backend/data/agent-private
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 libstdc++6 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 chemai \
    && useradd --uid 10001 --gid chemai --create-home chemai \
    && mkdir -p /app/chemai-backend/data \
    && chown -R chemai:chemai /app
COPY --from=python-deps /opt/venv /opt/venv
WORKDIR /app/chemai-backend
COPY --chown=chemai:chemai chemai-backend/app ./app
COPY --chown=chemai:chemai chemai-backend/alembic ./alembic
COPY --chown=chemai:chemai chemai-backend/main.py chemai-backend/alembic.ini ./
# main.py serves ../chemai-frontend/dist and its /assets from FastAPI itself.
COPY --from=frontend --chown=chemai:chemai /build/frontend/dist /app/chemai-frontend/dist
COPY deploy/start.sh /usr/local/bin/chemai-start
# Windows checkouts may have CRLF and no executable bit.
RUN sed -i 's/\r$//' /usr/local/bin/chemai-start \
    && chmod 755 /usr/local/bin/chemai-start
USER chemai
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=3).close()"]
CMD ["/usr/local/bin/chemai-start"]
