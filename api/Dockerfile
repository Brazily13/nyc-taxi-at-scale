# Cloud Run image for the dashboard API. Build from the repo root:
#   docker build -f api/Dockerfile -t nyc-taxi-api .
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080 DATA_BACKEND=bigquery
WORKDIR /app

COPY api/requirements.txt /app/api/requirements.txt
RUN pip install --no-cache-dir -r /app/api/requirements.txt

COPY api /app/api

# Run as an unprivileged user (least privilege inside the container too).
RUN useradd --create-home --uid 10001 appuser
USER appuser

CMD exec uvicorn api.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --no-server-header
