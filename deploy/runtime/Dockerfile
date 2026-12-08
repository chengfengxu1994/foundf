FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PIP_NO_CACHE_DIR=1 \
    HOME=/tmp

WORKDIR /app
ARG PIP_INDEX_URL=https://pypi.org/simple
COPY requirements-lock.txt ./
RUN python -m pip install --no-cache-dir --index-url "${PIP_INDEX_URL}" \
    --retries 5 --timeout 60 -r requirements-lock.txt

COPY . .
RUN mkdir -p /app/data /app/reports /tmp/.cache \
    && chown -R 1000:1000 /app/data /app/reports /tmp/.cache

USER 1000:1000
CMD ["python", "-m", "foundf_db.runtime_scheduler", "--help"]
