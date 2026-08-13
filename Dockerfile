# OpenRx — single-host deploy (API + Vite UI) for Render / Railway / Fly.io.
# Local dev still uses uvicorn + Vite separately; Docker is only for the cloud box.

# --- frontend build (same-origin: empty VITE_API_URL → relative /api calls) ---
FROM node:22-bookworm-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
ENV VITE_API_URL=
RUN npm run build

# --- API runtime ---
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app \
    HF_HOME=/app/data/db/.hf \
    OPENRX_FRONTEND_DIST=/app/frontend/dist

# tesseract-ocr backs pytesseract (image intake). PyMuPDF ships self-contained wheels.
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
# CPU-only torch FIRST. The default sentence-transformers dependency resolution
# pulls the CUDA build — ~2.5 GB of GPU runtime this app never uses.
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir -r requirements.txt

COPY . .
COPY --from=frontend /frontend/dist /app/frontend/dist

# Persistent disk mounts here. Reference + auth SQLite live on it.
VOLUME ["/app/data/db"]

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
    CMD curl -fsS http://localhost:${PORT:-8000}/api/health || exit 1

CMD ["sh", "-c", "uvicorn backend.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
