FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PIP_NO_CACHE_DIR=1 \
    HOME=/tmp

WORKDIR /app
ARG PIP_INDEX_URL=https://pypi.org/simple
COPY deploy/dashboard/requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --index-url "${PIP_INDEX_URL}" \
    --retries 5 --timeout 60 -r requirements.txt

COPY . .
RUN mkdir -p /app/data /app/reports /tmp/.cache \
    && chown -R 1000:1000 /app/data /app/reports /tmp/.cache

USER 1000:1000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 --start-period=15s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/status', timeout=3)"

CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
