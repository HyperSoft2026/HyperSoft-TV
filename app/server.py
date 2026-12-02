#!/usr/bin/env python3
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

MEDIA_DIR = Path(os.environ.get("MEDIA_DIR", "/data/media/videos"))
LEGACY_MEDIA_DIR = Path("/data/media")
PLAYLIST_FILE = Path(os.environ.get("PLAYLIST_FILE", "/data/playlist.json"))
HLS_DIR = Path(os.environ.get("HLS_DIR", "/data/hls"))
TOKEN = os.environ.get("ADMIN_API_TOKEN", "")
PORT = int(os.environ.get("API_PORT", "8000"))
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,180}$")
VIDEO_EXTENSIONS = {".mp4", ".m4v", ".mkv", ".mov", ".avi", ".webm", ".ts", ".mpg", ".mpeg", ".3gp"}
lock = threading.RLock()
restart_event = threading.Event()


def read_playlist():
    try:
        data = json.loads(PLAYLIST_FILE.read_text(encoding="utf-8"))
        items = data.get("items", [])
        if not isinstance(items, list):
            return []
        valid = []
        for item in items:
            name = item.get("file") if isinstance(item, dict) else None
            if isinstance(name, str) and SAFE_NAME.fullmatch(name) and (MEDIA_DIR / name).is_file():
                valid.append({"file": name, "title": str(item.get("title") or name)[:200]})
        return valid
    except (OSError, ValueError, TypeError):
        return []


class Handler(BaseHTTPRequestHandler):
    server_version = "HyperSoftTV/1.0"

    def log_message(self, fmt, *args):
        print("http: " + (fmt % args), flush=True)

    def send_json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        supplied = self.headers.get("X-Admin-Token", "")
        auth = self.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            supplied = auth[7:].strip()
        return bool(TOKEN) and supplied == TOKEN

    def require_auth(self):
        if not self.authorized():
            self.send_json(401, {"error": "Unauthorized. Configure ADMIN_API_TOKEN and send X-Admin-Token."})
            return False
        return True

    def do_GET(self):
        if self.path == "/api/status":
            items = read_playlist()
            self.send_json(200, {
                "channel": "HyperSoft TV",
                "status": "playing" if items and (HLS_DIR / "channel1.m3u8").exists() else ("starting" if items else "idle"),
                "playlist_items": len(items),
                "stream": "/live/channel1.m3u8",
                "admin_api_configured": bool(TOKEN)
            })
        elif self.path == "/api/playlist":
            self.send_json(200, {"items": read_playlist()})
        elif self.path == "/api/media":
            self.send_json(200, {"files": sorted(p.name for p in MEDIA_DIR.iterdir() if p.is_file())})
        else:
            self.send_json(404, {"error": "Not found"})

    def do_POST(self):
        if not self.require_auth():
            return
        if self.path == "/api/playlist":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 2 or length > 1024 * 1024:
                    raise ValueError("Playlist body size is invalid")
                payload = json.loads(self.rfile.read(length))
                items = payload.get("items")
                if not isinstance(items, list) or len(items) > 500:
                    raise ValueError("items must be an array with at most 500 entries")
                clean = []
                for item in items:
                    name = item.get("file") if isinstance(item, dict) else None
                    if not isinstance(name, str) or not SAFE_NAME.fullmatch(name):
                        raise ValueError("Invalid media filename")
                    if not (MEDIA_DIR / name).is_file():
                        raise ValueError("Media file not found: " + name)
                    clean.append({"file": name, "title": str(item.get("title") or name)[:200]})
                PLAYLIST_FILE.parent.mkdir(parents=True, exist_ok=True)
                temp = PLAYLIST_FILE.with_suffix(".tmp")
                temp.write_text(json.dumps({"items": clean}, ensure_ascii=False, indent=2), encoding="utf-8")
                temp.replace(PLAYLIST_FILE)
                restart_event.set()
                self.send_json(200, {"ok": True, "items": len(clean)})
            except (ValueError, OSError, json.JSONDecodeError) as exc:
                self.send_json(400, {"error": str(exc)})
        elif self.path == "/api/playback/restart":
            restart_event.set()
            self.send_json(202, {"ok": True, "message": "Playback restart requested"})
        else:
            self.send_json(404, {"error": "Not found"})

    def do_PUT(self):
        if not self.require_auth():
            return
        if not self.path.startswith("/api/media/"):
            self.send_json(404, {"error": "Not found"})
            return
        name = unquote(self.path[len("/api/media/"):])
        if not SAFE_NAME.fullmatch(name) or name in {".", ".."}:
            self.send_json(400, {"error": "Invalid filename"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                raise ValueError("Empty upload")
            if length > 20 * 1024 * 1024 * 1024:
                raise ValueError("File exceeds 20 GB limit")
            MEDIA_DIR.mkdir(parents=True, exist_ok=True)
            target = MEDIA_DIR / name
            temp = MEDIA_DIR / (name + ".uploading")
            remaining = length
            with temp.open("wb") as out:
                while remaining:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ValueError("Upload ended unexpectedly")
                    out.write(chunk)
                    remaining -= len(chunk)
            temp.replace(target)

            # Automatically append every successful upload to the broadcast playlist.
            # Keep existing order and avoid adding the same filename twice.
            with lock:
                current_items = read_playlist()
                if not any(item["file"] == name for item in current_items):
                    current_items.append({"file": name, "title": Path(name).stem})
                    PLAYLIST_FILE.parent.mkdir(parents=True, exist_ok=True)
                    playlist_temp = PLAYLIST_FILE.with_suffix(".tmp")
                    playlist_temp.write_text(
                        json.dumps({"items": current_items}, ensure_ascii=False, indent=2),
                        encoding="utf-8"
                    )
                    playlist_temp.replace(PLAYLIST_FILE)
                restart_event.set()

            self.send_json(201, {
                "ok": True,
                "file": name,
                "bytes": length,
                "queued": True,
                "playlist_items": len(read_playlist())
            })
        except (ValueError, OSError) as exc:
            try:
                (MEDIA_DIR / (name + ".uploading")).unlink(missing_ok=True)
            except OSError:
                pass
            self.send_json(400, {"error": str(exc)})

    def do_DELETE(self):
        if not self.require_auth():
            return
        if not self.path.startswith("/api/media/"):
            self.send_json(404, {"error": "Not found"})
            return
        name = unquote(self.path[len("/api/media/"):])
        if not SAFE_NAME.fullmatch(name):
            self.send_json(400, {"error": "Invalid filename"})
            return
        try:
            (MEDIA_DIR / name).unlink()
            restart_event.set()
            self.send_json(200, {"ok": True})
        except FileNotFoundError:
            self.send_json(404, {"error": "Media file not found"})

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Allow", "GET, POST, PUT, DELETE, OPTIONS")
        self.end_headers()


def run_scheduler():
    from scheduler import run
    run(restart_event, read_playlist, MEDIA_DIR, HLS_DIR)


if __name__ == "__main__":
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    # Preserve files from the previous default layout (/data/media/*).
    if os.environ.get("MEDIA_DIR") is None and LEGACY_MEDIA_DIR != MEDIA_DIR and LEGACY_MEDIA_DIR.is_dir():
        for legacy_file in LEGACY_MEDIA_DIR.iterdir():
            if legacy_file.is_file() and not legacy_file.name.endswith(".uploading"):
                destination = MEDIA_DIR / legacy_file.name
                if not destination.exists():
                    legacy_file.replace(destination)
    HLS_DIR.mkdir(parents=True, exist_ok=True)
    # If no valid playlist exists yet, queue existing videos without re-upload.
    if not read_playlist():
        existing_videos = sorted(
            (p for p in MEDIA_DIR.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS),
            key=lambda p: p.name.lower()
        )
        if existing_videos:
            PLAYLIST_FILE.parent.mkdir(parents=True, exist_ok=True)
            PLAYLIST_FILE.write_text(
                json.dumps({"items": [{"file": p.name, "title": p.stem} for p in existing_videos]}, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
            print("startup: queued " + str(len(existing_videos)) + " existing video(s)", flush=True)
    threading.Thread(target=run_scheduler, daemon=True).start()
    print("HyperSoft TV API starting on 127.0.0.1:" + str(PORT), flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
