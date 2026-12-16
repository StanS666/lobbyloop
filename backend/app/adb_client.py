"""Network ADB wrapper.

`adb connect` often exits 0 even when the connection failed, so success is
parsed from the text. After a sleep/wake key we read `dumpsys power` to see
whether wakefulness actually changed. Delivery of the key is not the same as
the panel turning off, especially once HyperOS has dropped into deep standby.
"""

from __future__ import annotations

import re
import subprocess
import time
from dataclasses import dataclass

from app.config import get_settings

KEY_SLEEP = "KEYCODE_SLEEP"
KEY_WAKEUP = "KEYCODE_WAKEUP"
ASLEEP_STATES = {"asleep", "dozing", "dreaming", "sleeping"}


def toggle_is_safe(current: str | None, want: str) -> bool:
    """`power` keys toggle. Send one only when dumpsys already shows the opposite state."""
    if want == "asleep":
        return current == "awake"
    if want == "awake":
        return current in ASLEEP_STATES
    return False


@dataclass(frozen=True)
class AdbResult:
    ok: bool
    delivered: bool
    detail: str
    wakefulness: str | None = None


def run_adb(args: list[str], timeout: int = 20) -> tuple[int, str]:
    binary = get_settings().adb_path
    try:
        completed = subprocess.run(
            [binary, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        return 127, "未找到 adb。Docker 镜像里应已包含 platform-tools。"
    except subprocess.TimeoutExpired:
        return 124, "adb 超时。电视可能已关闭网络调试，或 IP 不通。"
    text = ((completed.stdout or "") + ("\n" + completed.stderr if completed.stderr else "")).strip()
    return completed.returncode, text


def connect_ok(output: str) -> bool:
    text = output.lower()
    if "cannot connect" in text or "failed to connect" in text or "connection refused" in text:
        return False
    return "connected to" in text or "already connected" in text


def parse_wakefulness(dump: str) -> str | None:
    match = re.search(r"mWakefulness=([A-Za-z]+)", dump)
    if match:
        return match.group(1).lower()
    if re.search(r"Display Power:\s*state=OFF", dump, re.I):
        return "asleep"
    if re.search(r"Display Power:\s*state=ON", dump, re.I):
        return "awake"
    return None


def _serial(ip: str, port: int) -> str:
    return f"{ip}:{port}"


_ADB_UNREACHABLE = (
    "澎湃 OS 需要先用 USB 执行一次 adb tcpip 5555，并在电视上点允许。"
    "只打开「ADB 调试」往往不会监听 5555。深度待机后这个端口会消失，软件就叫不醒了。"
)


def with_adb_hint(detail: str) -> str:
    text = detail or "无法连接网络 ADB"
    lowered = text.lower()
    if "tcpip" in lowered or "未找到 adb" in text or "尚未允许" in text or "unauthorized" in lowered:
        return text
    return f"{text}。{_ADB_UNREACHABLE}"


def connect_state(ip: str, port: int) -> AdbResult:
    code, output = run_adb(["connect", _serial(ip, port)])
    if code == 127:
        return AdbResult(False, False, output)
    if not connect_ok(output):
        return AdbResult(False, False, with_adb_hint(output or "无法连接网络 ADB"))
    state_code, state = run_adb(["-s", _serial(ip, port), "get-state"])
    cleaned = state.strip().splitlines()[-1].strip() if state else ""
    if state_code == 0 and cleaned == "device":
        return AdbResult(True, True, f"已连接 {_serial(ip, port)}，状态 device")
    if "unauthorized" in state.lower():
        return AdbResult(
            False,
            False,
            "电视还没有允许这台服务器的调试授权。请在电视弹窗里勾选始终允许。",
        )
    return AdbResult(False, False, state or "ADB 已连接但状态不是 device")


def shell(ip: str, port: int, command: str) -> tuple[int, str]:
    connected = connect_state(ip, port)
    if not connected.ok:
        return 1, connected.detail
    return run_adb(["-s", _serial(ip, port), "shell", command])


def state_matches(current: str | None, expect: str) -> bool:
    if expect == "asleep":
        return current in ASLEEP_STATES
    if expect == "awake":
        return current == "awake"
    return False


def current_wakefulness(ip: str, port: int) -> str | None:
    code, dump = shell(ip, port, "dumpsys power")
    if code != 0 and "mWakefulness" not in dump and "Display Power" not in dump:
        return None
    return parse_wakefulness(dump)


class AdbSession:
    """One `adb connect` for a whole sleep or wake attempt.

    Later shell commands reuse the serial. Connect and get-state use a short
    timeout so a dark television does not hold the admin button for 20s each.
    """

    def __init__(self, ip: str, port: int):
        self.serial = _serial(ip, port)
        self.ready = False
        self.detail = ""
        self.last_state: str | None = None

    def connect(self, timeout: int = 5) -> bool:
        if self.ready:
            return True
        code, output = run_adb(["connect", self.serial], timeout=timeout)
        if code == 127:
            self.detail = output
            return False
        if not connect_ok(output):
            self.detail = with_adb_hint(output or "无法连接网络 ADB")
            return False
        state_code, state = run_adb(["-s", self.serial, "get-state"], timeout=timeout)
        cleaned = state.strip().splitlines()[-1].strip() if state else ""
        if state_code == 0 and cleaned == "device":
            self.ready = True
            self.detail = f"已连接 {self.serial}"
            return True
        if "unauthorized" in state.lower():
            self.detail = "电视还没有允许这台服务器的调试授权。请在电视弹窗里勾选始终允许。"
            return False
        self.detail = state or "ADB 已连接但状态不是 device"
        return False

    def shell(self, *parts: str, timeout: int = 6) -> tuple[int, str]:
        if not self.ready and not self.connect():
            return 1, self.detail
        return run_adb(["-s", self.serial, "shell", *parts], timeout=timeout)

    def read_power(self, timeout: int = 12) -> str | None:
        code, dump = self.shell("dumpsys", "power", timeout=timeout)
        if code != 0 and "mWakefulness" not in dump and "Display Power" not in dump:
            self.last_state = None
            return None
        self.last_state = parse_wakefulness(dump)
        return self.last_state

    def poll_power(self, expect: str, budget: float, interval: float) -> tuple[bool, int]:
        """Read wakefulness immediately, then about once a second until `budget`."""
        started = time.monotonic()
        deadline = started + max(0.0, budget)
        sample = 0
        while True:
            sample += 1
            remaining = deadline - time.monotonic()
            if sample > 1 and remaining < 1:
                break
            # The first read may be a slow dumpsys. Later reads stay inside the budget.
            if sample == 1 and budget >= 8:
                timeout = 8
            else:
                timeout = max(2, min(4, int(max(remaining, 1))))
            self.read_power(timeout=timeout)
            if state_matches(self.last_state, expect):
                return True, int((time.monotonic() - started) * 1000)
            now = time.monotonic()
            if now >= deadline:
                break
            time.sleep(min(max(0.0, interval), deadline - now))
        return False, int((time.monotonic() - started) * 1000)


def confirm_wakefulness(ip: str, port: int, expect: str) -> tuple[bool, str | None, str]:
    return _confirm(_serial(ip, port), expect)


def _confirm(serial: str, expect: str) -> tuple[bool, str | None, str]:
    settings = get_settings()
    last: str | None = None
    for _ in range(settings.adb_confirm_attempts):
        if settings.adb_confirm_delay:
            time.sleep(settings.adb_confirm_delay)
        code, dump = run_adb(["-s", serial, "shell", "dumpsys", "power"])
        if code == 127:
            return False, None, dump
        last = parse_wakefulness(dump)
        if expect == "asleep" and last in {"asleep", "dozing", "dreaming", "sleeping"}:
            return True, last, f"系统电源状态已变为 {last}"
        if expect == "awake" and last == "awake":
            return True, last, "系统电源状态为 Awake"
    if last is None:
        return False, None, "按键已发送，但读不到电源状态。有些澎湃 OS 会限制 dumpsys。"
    return False, last, f"按键已发送，电源状态仍是 {last}，屏幕可能没有真正变化。"


def keyevent(ip: str, port: int, key: str, expect: str) -> AdbResult:
    connected = connect_state(ip, port)
    if not connected.ok:
        return connected
    serial = _serial(ip, port)
    code, output = run_adb(["-s", serial, "shell", "input", "keyevent", key])
    if code != 0:
        return AdbResult(False, False, output or "发送按键失败")
    confirmed, wake, detail = _confirm(serial, expect)
    return AdbResult(confirmed, True, detail, wake)


def ping_host(ip: str) -> tuple[bool, str]:
    try:
        completed = subprocess.run(
            ["ping", "-c", "1", "-W", "2", ip],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except FileNotFoundError:
        return False, "系统没有 ping 命令"
    except subprocess.TimeoutExpired:
        return False, "ping 超时"
    if completed.returncode == 0:
        return True, "可以 ping 通"
    return False, "ping 不通"


def tcp_open(ip: str, port: int, timeout: float = 2.0) -> bool:
    import socket

    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False
