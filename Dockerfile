FROM python:3.12-slim

ARG VERSION=0.0.0
LABEL org.opencontainers.image.title="docker-updater" \
      org.opencontainers.image.description="Docker container auto-update manager with Web UI" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.source="https://github.com/haoyu010/docker-updater"

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    PORT=3009 \
    APP_VERSION=${VERSION}

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY static ./static
COPY VERSION ./VERSION

EXPOSE 3009
VOLUME ["/data"]

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
