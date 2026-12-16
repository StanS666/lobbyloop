"""Xiaomi HyperOS television LAN API on port 6095.

The controller query uses a doubled ampersand. A normal single '&' is ignored
by the builds this was checked against. Deep standby usually closes the port,
so a failed call is not a bug in the URL.
"""

from __future__ import annotations

import os
import urllib.error
import urllib.request

PACKAGE = os.environ.get("SIGNAGE_PACKAGE", "org.lobbyloop.player")
PORT = 6095


def alive_url(ip: str) -> str:
    return f"http://{ip}:{PORT}/request?action=isalive"


def start_url(ip: str, package: str | None = None) -> str:
    name = package or PACKAGE
    return f"http://{ip}:{PORT}/controller?action=startapp&&type=packagename&packagename={name}"


def key_url(ip: str, keycode: str) -> str:
    return f"http://{ip}:{PORT}/controller?action=keyevent&&keycode={keycode}"


def send_key(ip: str, keycode: str, timeout: float = 1.5) -> tuple[bool, str]:
    if not ip:
        return False, "未填写电视 IP"
    status, body = http_get(key_url(ip, keycode), timeout=timeout)
    if status == 200:
        return True, f"已向小米接口发送按键 {keycode}。这只说明请求到了，不说明屏幕变了。"
    return False, f"小米按键 {keycode} 没有送到：{body[:120] or '6095 无响应'}"


def _attempts() -> int:
    try:
        return max(1, int(os.environ.get("MITV_ATTEMPTS", "2")))
    except ValueError:
        return 2


def _delay() -> float:
    try:
        return max(0.0, float(os.environ.get("MITV_DELAY", "0.4")))
    except ValueError:
        return 0.4


def http_get(url: str, timeout: float = 2.5) -> tuple[int, str]:
    request = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(4096).decode("utf-8", errors="replace")
            return response.status, body.strip()
    except urllib.error.HTTPError as exc:
        body = exc.read(512).decode("utf-8", errors="replace")
        return exc.code, body.strip()
    except Exception as exc:
        return 0, str(exc)


def _looks_ok(status: int, body: str) -> bool:
    if status < 200 or status >= 300:
        return False
    lowered = body.lower()
    if "error" in lowered or "fail" in lowered or "exception" in lowered:
        return False
    return True


def open_signage(
    ip: str,
    package: str | None = None,
    attempts: int | None = None,
    delay: float | None = None,
    timeout: float = 2.5,
) -> tuple[bool, str]:
    """Wait until port 6095 answers, then ask the system UI to start our package."""
    import time

    if not ip:
        return False, "未填写电视 IP，无法通过小米接口打开播放器"
    total = _attempts() if attempts is None else max(1, attempts)
    pause = _delay() if delay is None else max(0.0, delay)
    alive = alive_url(ip)
    start = start_url(ip, package)
    last = "6095 没有响应"
    for attempt in range(1, total + 1):
        status, body = http_get(alive, timeout=timeout)
        if _looks_ok(status, body) or status == 200:
            open_status, open_body = http_get(start, timeout=timeout)
            if _looks_ok(open_status, open_body) or open_status == 200:
                return True, f"已请求小米桌面打开 {package or PACKAGE}（HTTP {open_status}）"
            last = f"电视在线，但打开应用失败：HTTP {open_status} {open_body[:120]}"
        else:
            last = f"小米 6095 未响应（{body[:120] or '无返回'}）。电视深度待机后这个端口通常是关的。"
        if attempt < total and pause:
            time.sleep(pause)
    return False, last
