#!/usr/bin/env python3
"""Pretend to be the store TV: poll the playlist, cache one file, send a heartbeat.

Example:
  python scripts/fake_tv.py --base http://192.0.2.10:8780 --screen main
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path


def request(url: str, method: str = "GET", payload: dict | None = None, token: str = "") -> tuple[int, bytes]:
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Accept": "application/json"}
    if payload is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["X-TV-Token"] = token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def active_names(sync: dict) -> list[str]:
    if sync.get("power", {}).get("mode") == "blackout":
        return []
    return [item["name"] for item in sync.get("items") or [] if item.get("active")]


def run_once(base: str, screen: str, token: str, cache: Path | None) -> dict:
    status, body = request(f"{base}/api/tv/sync?screen_id={screen}", token=token)
    if status != 200:
        raise SystemExit(f"同步失败 HTTP {status}：{body.decode(errors='replace')[:300]}")
    sync = json.loads(body)
    names = active_names(sync)
    mode = sync.get("power", {}).get("mode")
    if mode == "blackout":
        print(f"屏幕 {screen}：息屏，不播放。")
    elif names:
        print(f"屏幕 {screen}：正在播放 {('、'.join(names))}")
    else:
        print(f"屏幕 {screen}：没有到点的内容，显示品牌画面。")
    downloaded = None
    if cache is not None:
        cache.mkdir(parents=True, exist_ok=True)
        for item in sync.get("items") or []:
            target = cache / item["media_id"]
            media_status, content = request(base + item["url"], token=token)
            if media_status != 200:
                print(f"下载失败 {item['name']} HTTP {media_status}")
                continue
            digest = hashlib.sha256(content).hexdigest()
            if digest != item["sha256"]:
                raise SystemExit(f"校验失败 {item['name']}")
            target.write_bytes(content)
            downloaded = item["name"]
            print(f"已缓存 {item['name']}（{len(content)} 字节）")
            break
    playback = "blackout" if mode == "blackout" else ("playing" if names else "idle")
    heartbeat = {
        "screen_id": screen,
        "app_version": "fake-1.0.0",
        "mode": playback,
        "current_media_name": names[0] if names else "",
        "cache_count": 1 if downloaded else 0,
        "cache_bytes": 1 if downloaded else 0,
        "free_bytes": 1024,
        "device_admin": False,
        "revision": sync.get("revision") or "",
        "message": "模拟播放器",
    }
    status, body = request(f"{base}/api/tv/heartbeat", "POST", heartbeat, token)
    if status != 200:
        raise SystemExit(f"心跳失败 HTTP {status}：{body.decode(errors='replace')[:300]}")
    print("心跳已上报。")
    commands = sync.get("commands") or []
    if commands:
        results = []
        for command in commands:
            ok = True
            detail = "模拟播放器已收到"
            if command["type"] in {"local_sleep", "blackout"}:
                detail = "模拟播放器进入黑屏"
            results.append({"type": command["type"], "ok": ok, "device_admin": False, "detail": detail})
        status, body = request(
            f"{base}/api/tv/ack",
            "POST",
            {"screen_id": screen, "command_ids": [command["id"] for command in commands], "results": results},
            token,
        )
        if status != 200:
            raise SystemExit(f"确认指令失败 HTTP {status}")
        print(f"已确认 {len(commands)} 条指令。")
    return sync


def main() -> int:
    parser = argparse.ArgumentParser(description="模拟循环展播电视播放器")
    parser.add_argument("--base", default="http://127.0.0.1:8780")
    parser.add_argument("--screen", default="main")
    parser.add_argument("--token", default="")
    parser.add_argument("--cycles", type=int, default=1)
    parser.add_argument("--cache", default="")
    args = parser.parse_args()
    cache = Path(args.cache) if args.cache else None
    if cache is None and args.cycles:
        cache = Path(tempfile.mkdtemp(prefix="signage-fake-"))
    for _ in range(max(1, args.cycles)):
        run_once(args.base.rstrip("/"), args.screen, args.token, cache)
    return 0


if __name__ == "__main__":
    sys.exit(main())
