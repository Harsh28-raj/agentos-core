# Orbavel backend: FastAPI + LangGraph, one uvicorn worker (the per-thread run lock and the
# rate-limit windows are per process: scale with more containers + a shared store, not workers).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=10000 \
    UPLOAD_DIR=/data/uploads \
    FASTEMBED_CACHE_PATH=/data/fastembed

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY scripts ./scripts

# Never run as root; uploads and the embedding-model cache live in a volume
RUN useradd --create-home --uid 10001 orbavel \
    && mkdir -p /data/uploads /data/fastembed \
    && chown -R orbavel:orbavel /data /app
USER orbavel

EXPOSE 10000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:10000/', timeout=4)"

# --proxy-headers lets uvicorn report the real scheme/host behind a reverse proxy. The client IP used
# for rate limits comes from X-Forwarded-For only when TRUST_PROXY_HEADERS=true.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers"]
