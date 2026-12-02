import hashlib
import os
import subprocess
import time
from pathlib import Path


def run(restart_event, read_playlist, media_dir: Path, hls_dir: Path):
    process = None
    current_hash = None
    concat_file = hls_dir / "playlist.ffconcat"
    log_path = hls_dir / "ffmpeg.log"
    hls_dir.mkdir(parents=True, exist_ok=True)

    def stop():
        nonlocal process
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        process = None

    while True:
        items = read_playlist()
        signature = hashlib.sha256(repr(items).encode()).hexdigest()
        changed = signature != current_hash or restart_event.is_set()
        if changed:
            restart_event.clear()
            stop()
            current_hash = signature
            if items:
                lines = ["ffconcat version 1.0"]
                for item in items:
                    path = str((media_dir / item["file"]).resolve())
                    # Names are restricted by the API to a safe character set.
                    lines.append("file '" + path.replace("'", "'\\''") + "'")
                concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
                for stale in hls_dir.glob("segment_*.ts"):
                    stale.unlink(missing_ok=True)
                (hls_dir / "channel1.m3u8").unlink(missing_ok=True)
                cmd = [
                    "ffmpeg", "-hide_banner", "-loglevel", "warning", "-re",
                    "-stream_loop", "-1", "-f", "concat", "-safe", "0",
                    "-i", str(concat_file),
                    "-map", "0:v:0?", "-map", "0:a:0?",
                    "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
                    "-pix_fmt", "yuv420p", "-r", "25", "-g", "50", "-keyint_min", "50",
                    "-c:a", "aac", "-b:a", "128k", "-ac", "2",
                    "-f", "hls", "-hls_time", "6", "-hls_list_size", "10",
                    "-hls_flags", "delete_segments+append_list+independent_segments+program_date_time",
                    "-hls_segment_filename", str(hls_dir / "segment_%06d.ts"),
                    str(hls_dir / "channel1.m3u8")
                ]
                try:
                    log = open(log_path, "ab", buffering=0)
                    process = subprocess.Popen(cmd, stdout=log, stderr=log)
                    print("scheduler: started FFmpeg for " + str(len(items)) + " playlist item(s)", flush=True)
                except OSError as exc:
                    print("scheduler: could not start FFmpeg: " + str(exc), flush=True)
                    process = None
            else:
                (hls_dir / "channel1.m3u8").unlink(missing_ok=True)
                print("scheduler: playlist empty; waiting for media", flush=True)
        elif items and (process is None or process.poll() is not None):
            print("scheduler: FFmpeg stopped; retrying", flush=True)
            current_hash = None
        time.sleep(3)
