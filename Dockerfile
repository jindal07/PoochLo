# PoochLo gateway and app in one container: FastAPI serves the built frontend and the /ws/live voice socket.
# Build from the repository root (infra/deploy_gateway.sh does this through Cloud Build).

FROM node:22-slim AS web
WORKDIR /src/frontend
ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
RUN pip install --no-cache-dir uv==0.13.8
# The layout mirrors the repository, because the gateway finds data/ and frontend/dist relative to backend/.
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/app ./app
# Embeddings of the documents, so a new instance starts without re-embedding them. Rebuilt on demand if stale.
COPY backend/.cache ./.cache
COPY data /app/data
COPY --from=web /src/frontend/dist /app/frontend/dist
RUN useradd --system --no-create-home poochlo && chown -R poochlo /app/backend/.cache
USER poochlo
CMD ["sh", "-c", "exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
