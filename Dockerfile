# One image for Cloud Run: the FastAPI backend serves the API, the voice WebSocket and the
# built React app from the same origin (no CORS, wss:// on the same host).

# --- frontend build ---
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# --- backend ---
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PORT=8080
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ ./
COPY --from=web /web/dist /app/frontend/dist
RUN useradd --uid 10001 --no-create-home kaam && mkdir -p /app/backend/uploads && chown kaam /app/backend/uploads
USER kaam
# Cloud Run terminates TLS and forwards; keep WebSockets alive through idle proxies.
CMD exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips="*" --ws-ping-interval 20 --ws-ping-timeout 20
