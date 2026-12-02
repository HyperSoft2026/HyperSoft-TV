# HyperSoft TV

A Docker-based, single-channel scheduled TV playout service for Clever Cloud. It uses FFmpeg to loop an administrator-managed video playlist into an HLS stream and exposes an M3U playlist for compatible IPTV clients such as NetLink.

## Features

- Continuous FFmpeg HLS playout from a repeating ordered playlist.
- Browser player and simple administrator panel.
- Upload media using the admin panel (20 GB per file limit in the API).
- M3U endpoint at `/playlist.m3u`.
- HLS endpoint at `/live/channel1.m3u8`.
- No database required for the initial single-channel version.

## Required environment variables

- `ADMIN_API_TOKEN`: set a long, random secret before using the admin API. Without it, all write operations remain locked.
- `PORT`: supplied by Clever Cloud; defaults to 8080.
- `MEDIA_DIR`, `HLS_DIR`, `PLAYLIST_FILE`: optional paths; defaults are under `/data`.

## Clever Cloud deployment

Deploy this repository as a Docker application. The root-level `Dockerfile` is required. The container starts Nginx, the Python API and FFmpeg scheduler under Supervisor.

The application stores uploaded channel videos in `/data/media/videos`, the generated HLS stream in `/data/hls`, and the playlist in `/data/playlist.json`. Attach a persistent volume at `/data` if your selected hosting offer supports it. On first startup after this update, existing files directly inside the old `/data/media` directory are moved into `/data/media/videos` when no same-named destination exists. Video files belong on the persistent volume, not in Git. FS Buckets FTP credentials (`BUCKET_FTP_USERNAME`, `BUCKET_FTP_PASSWORD`, `BUCKET_HOST`) are not a mounted filesystem and are not automatically consumed by this version; do not assume media is persistent until a persistent mount or explicit FTP/S3 integration is configured.

## Use

1. Set `ADMIN_API_TOKEN` in Clever Cloud.
2. Open the application URL and connect in the Administrator section.
3. Upload videos; each new upload is automatically appended to the broadcast queue.
4. If the playlist is empty on startup, existing supported video files in the media folder are queued automatically (alphabetically). You can still edit the JSON playlist to change the order or remove items. Example:

```json
{
  "items": [
    {"file": "opening.mp4", "title": "Opening"},
    {"file": "documentary.mp4", "title": "Documentary"}
  ]
}
```

5. The playlist repeats continuously. The broadcast URL is `https://YOUR-APP/live/channel1.m3u8`; the M3U URL is `https://YOUR-APP/playlist.m3u`.

Only use videos and streams you own or are licensed to broadcast. Transcoding consumes CPU; test with a short 720p clip and verify the hosting plan's CPU, memory, bandwidth, storage and continuous-process limits before public use.
