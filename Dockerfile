FROM python:3.12-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

RUN echo "os-refresh 2026-12-22" && apk upgrade --no-cache

WORKDIR /app/payguard-x/backend

COPY payguard-x/backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY payguard-x/index.html payguard-x/style.css payguard-x/backend-bridge.js /app/payguard-x/
COPY payguard-x/backend/app /app/payguard-x/backend/app

RUN addgroup --system appuser \
    && adduser --system --ingroup appuser appuser \
    && mkdir -p /app/payguard-x/backend/data \
    && chown -R appuser:appuser /app

# SQLite lives on the container's writable layer (Free plan has no persistent disk).
ENV PAYGUARD_DB=/app/payguard-x/backend/data/payguard.sqlite3

USER appuser
EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
