FROM python:3.12-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates ffmpeg iputils-ping tzdata adb \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app

ENV PYTHONUNBUFFERED=1 \
    HOME=/data \
    DATA_DIR=/data \
    MEDIA_DIR=/data/media \
    DB_PATH=/data/signage.db \
    PORT=8780 \
    HOST=0.0.0.0 \
    TZ=Asia/Shanghai \
    SIGNAGE_PACKAGE=org.lobbyloop.player

EXPOSE 8780
VOLUME ["/data"]
CMD ["python", "-m", "app"]
