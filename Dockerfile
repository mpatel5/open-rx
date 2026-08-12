# OpenRx API — deployable to Render / Railway / Fly.io.
# NOT deployable to Vercel: see docs/deployment.md for why.

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app \
    HF_HOME=/app/data/db/.hf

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

# Persistent disk mounts here. Reference + auth SQLite live on it.
VOLUME ["/app/data/db"]

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
    CMD curl -fsS http://localhost:${PORT:-8000}/ || exit 1

CMD ["sh", "-c", "uvicorn backend.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
