#!/bin/sh
set -eu
: "${PORT:=8080}"
: "${MEDIA_DIR:=/data/media}"
: "${HLS_DIR:=/data/hls}"
: "${PLAYLIST_FILE:=/data/playlist.json}"
mkdir -p "$MEDIA_DIR" "$HLS_DIR" "$(dirname "$PLAYLIST_FILE")" /run/nginx
if [ ! -f "$PLAYLIST_FILE" ]; then
  printf '{\n  "items": []\n}\n' > "$PLAYLIST_FILE"
fi
envsubst '$PORT' < /etc/nginx/templates/default.conf.template > /etc/nginx/conf.d/default.conf
exec /usr/bin/supervisord -c /etc/supervisor/supervisord.conf
