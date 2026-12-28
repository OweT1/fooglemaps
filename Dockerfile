# ---- Stage 1: build the TelePromos Mini App ----
FROM node:22-alpine AS frontend
WORKDIR /app/frontend/telepromos
COPY frontend/telepromos/package.json frontend/telepromos/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/telepromos/ ./
COPY backend/commons/geo_config.json /app/backend/commons/geo_config.json
RUN npm run build

# ---- Stage 2: TelePromos backend + runtime ----
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS backend
WORKDIR /app
COPY backend/ /app/backend/
RUN cd backend && uv sync --frozen --no-dev
COPY --from=frontend /app/frontend/telepromos/dist /app/frontend/telepromos/dist

ENV PYTHONUNBUFFERED=1 \
    TELEPROMOS_SERVE_FRONTEND=true \
    TELEPROMOS_FRONTEND_DIST=/app/frontend/telepromos/dist

EXPOSE 8080
WORKDIR /app/backend
CMD ["sh", "-lc", "uv run uvicorn telepromos.main:app --host 0.0.0.0 --port ${PORT:-8080}"]