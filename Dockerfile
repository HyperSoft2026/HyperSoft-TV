FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PORT=8080 MEDIA_DIR=/data/media/videos HLS_DIR=/data/hls PLAYLIST_FILE=/data/playlist.json
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg nginx supervisor gettext-base ca-certificates python3 && rm -rf /var/lib/apt/lists/* && mkdir -p /app /data/media /data/hls /run/nginx
WORKDIR /app
COPY app/ /app/
COPY web/ /app/web/
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY supervisord.conf /etc/supervisor/conf.d/hypersoft-tv.conf
COPY start.sh /app/start.sh
RUN chmod +x /app/start.sh && mkdir -p /var/log/supervisor
EXPOSE 8080
VOLUME ["/data"]
CMD ["/app/start.sh"]
