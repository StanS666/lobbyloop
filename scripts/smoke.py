#!/usr/bin/env python3
"""End-to-end check against a running server, including a fake TV client."""

from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_tv import run_once  # noqa: E402

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8780").rstrip("/")
PASSWORD = os.environ["ADMIN_PASSWORD"]


def call(path: str, method: str = "GET", payload=None, headers=None, data=None, content_type=None):
    req_headers = dict(headers or {})
    body = data
    if payload is not None:
        body = json.dumps(payload).encode()
        req_headers["Content-Type"] = "application/json"
    if content_type:
        req_headers["Content-Type"] = content_type
    request = urllib.request.Request(BASE + path, data=body, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
            return response.status, dict(response.headers), raw
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


def must(status: int, expected: int, body: bytes, what: str):
    if status != expected:
        raise SystemExit(f"{what} 失败：HTTP {status} {body[:400]!r}")


def main() -> int:
    status, _, body = call("/api/health")
    must(status, 200, body, "健康检查")
    health = json.loads(body)
    print(f"服务正常，时区 {health['timezone']}，时间 {health['time']}")

    status, headers, body = call(
        "/api/login",
        "POST",
        {"password": PASSWORD},
        {"X-Requested-With": "signage"},
    )
    must(status, 200, body, "登录")
    cookie = headers.get("Set-Cookie") or headers.get("set-cookie")
    if not cookie or "lobbyloop_session=" not in cookie:
        raise SystemExit("登录没有下发会话")
    session = cookie.split(";", 1)[0]
    admin = {"X-Requested-With": "signage", "Cookie": session}

    boundary = "----signage"
    payload = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="大堂.png"\r\n'
        f"Content-Type: image/png\r\n\r\n"
    ).encode() + PNG + f"\r\n--{boundary}--\r\n".encode()
    status, _, body = call("/api/media", "POST", headers=admin, data=payload, content_type=f"multipart/form-data; boundary={boundary}")
    must(status, 200, body, "上传")
    media = json.loads(body)

    status, _, body = call("/api/playlists", "POST", {"name": "冒烟测试"}, admin)
    must(status, 200, body, "建立排期")
    playlist = json.loads(body)
    status, _, body = call(
        f"/api/playlists/{playlist['id']}",
        "PUT",
        {"name": "冒烟测试", "enabled": True, "exclusive": False, "priority": 1, "screen_ids": ["main"]},
        admin,
    )
    must(status, 200, body, "保存排期")
    status, _, body = call(
        f"/api/playlists/{playlist['id']}/items",
        "POST",
        {"media_id": media["id"], "duration_sec": 15},
        admin,
    )
    must(status, 200, body, "加入条目")

    with tempfile.TemporaryDirectory(prefix="lobbyloop-") as cache:
        sync = run_once(BASE, "main", os.environ.get("TV_API_TOKEN", ""), Path(cache))
    assert any(item["active"] and item["media_id"] == media["id"] for item in sync["items"])

    status, _, body = call("/api/dashboard", headers=admin)
    must(status, 200, body, "总览")
    screen = json.loads(body)["screens"][0]
    if not screen["online"]:
        raise SystemExit("模拟电视心跳后，总览仍显示离线")
    print(f"总览看到 {screen['name']} 在线，正在报告：{screen.get('current_media_name') or '空闲'}")

    status, _, body = call("/api/screens/main/power", "POST", {"action": "blackout"}, admin)
    must(status, 200, body, "黑屏")
    run_once(BASE, "main", os.environ.get("TV_API_TOKEN", ""), None)
    status, _, body = call("/api/screens/main", headers=admin)
    must(status, 200, body, "屏幕详情")
    diag = json.loads(body)["diagnostics"]["blackout"]["status"]
    if diag != "ok":
        raise SystemExit(f"黑屏没有被模拟电视确认，状态是 {diag}")
    status, _, body = call("/api/screens/main/power", "POST", {"action": "resume"}, admin)
    must(status, 200, body, "恢复播放")
    print("冒烟测试通过：登录、上传、排期、模拟电视、心跳、黑屏确认。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
