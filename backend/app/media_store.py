"""Upload, probe, and thumbnail media. Files are named by id, never by the original path."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from app.config import get_settings

EXT_INFO = {
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".png": ("image", "image/png"),
    ".webp": ("image", "image/webp"),
    ".mp4": ("video", "video/mp4"),
    ".webm": ("video", "video/webm"),
    ".mkv": ("video", "video/x-matroska"),
    ".mov": ("video", "video/quicktime"),
}


def clean_filename(name: str | None) -> str:
    text = Path(name or "").name.replace("\x00", "").strip()
    return text[:180] or "未命名"


def extension_for(filename: str | None) -> str | None:
    suffix = Path(filename or "").suffix.lower()
    if suffix in EXT_INFO:
        return suffix
    return None


def sniff_ok(path: Path, kind: str) -> bool:
    with path.open("rb") as handle:
        head = handle.read(32)
    if kind == "image":
        if head.startswith(b"\x89PNG\r\n\x1a\n") or head.startswith(b"\xff\xd8\xff"):
            return True
        return head.startswith(b"RIFF") and b"WEBP" in head[:16]
    if b"ftyp" in head[:32]:
        return True
    return head.startswith(b"\x1a\x45\xdf\xa3")


def probe_media(path: Path) -> dict:
    try:
        completed = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        data = json.loads(completed.stdout or "{}")
    except (FileNotFoundError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return {"width": None, "height": None, "duration_ms": None}
    streams = data.get("streams") or []
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    duration = (data.get("format") or {}).get("duration")
    duration_ms = None
    if duration:
        try:
            duration_ms = int(float(duration) * 1000)
        except ValueError:
            duration_ms = None
    width = height = None
    if video and video.get("width") and video.get("height"):
        width = int(video["width"])
        height = int(video["height"])
    return {"width": width, "height": height, "duration_ms": duration_ms}


def make_thumb(src: Path, dest: Path, kind: str) -> bool:
    command = ["ffmpeg", "-y", "-i", str(src), "-frames:v", "1", "-vf", "scale=720:-2", str(dest)]
    if kind == "video":
        command = [
            "ffmpeg",
            "-y",
            "-ss",
            "0.5",
            "-i",
            str(src),
            "-frames:v",
            "1",
            "-vf",
            "scale=720:-2",
            str(dest),
        ]
    try:
        completed = subprocess.run(command, capture_output=True, timeout=60)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0 and dest.exists() and dest.stat().st_size > 0


def media_path(media: dict) -> Path:
    return get_settings().media_dir / f"{media['id']}{media['ext']}"


def thumb_path(media_id: str) -> Path:
    return get_settings().media_dir / "thumbs" / f"{media_id}.jpg"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
