"""Power actions the scheduler and the admin 'test now' buttons share.

Sleep and wake try the last method that actually changed dumpsys power.
On this HyperOS set that is a state-checked power toggle: read wakefulness
once, and only then send KEYCODE_POWER or the Xiaomi 6095 power key.
cmd power, KEYCODE_SLEEP / KEYCODE_WAKEUP, and the named 6095 keys are
fallbacks. A toggle is never sent unless the last read is the opposite state.

The admin sleep/wake buttons return as soon as the job is queued. The
scheduler still waits, because nothing is sitting on that request.

Scheduled edges clear a manual override so the weekly timetable resumes.
Missing an edge does not leave the TV playing overnight: the poll's power.mode
is recomputed from the clock on every request.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime

from app import adb_client, mitv, repo, wol
from app.config import get_settings
from app.schedule import iso_weekday, parse_hhmm, plan_transitions

log = logging.getLogger("signage.power")

_lock = threading.Lock()

DIAG_METHODS = [
    "ping",
    "adb",
    "adb_sleep",
    "adb_wakeup",
    "wol",
    "blackout",
    "device_admin",
    "mitv",
    "power_method",
]

# Order when this screen has no remembered success. adb_power is KEYCODE_POWER.
POWER_METHODS = ("adb_power", "mitv_power", "cmd_power", "adb_key", "mitv_named")
POWER_LABEL = {
    "adb_power": "ADB 电源键",
    "mitv_power": "小米电源键",
    "cmd_power": "cmd power",
    "adb_key": "ADB 休眠/唤醒键",
    "mitv_named": "小米休眠/唤醒键",
}
TOGGLE_METHODS = frozenset({"adb_power", "mitv_power"})
PLAYER = f"{mitv.PACKAGE}/.MainActivity"


class BusyError(RuntimeError):
    pass


def _hold(wait: float = 0):
    if not _lock.acquire(timeout=wait):
        raise BusyError("上一条电源指令还在执行，请稍后再试")
    return _lock


def _result(
    method: str,
    success: bool,
    message: str,
    steps: list[dict] | None = None,
    elapsed_ms: int | None = None,
) -> dict:
    payload = {"method": method, "success": success, "message": message}
    if steps is not None:
        payload["steps"] = steps
    if elapsed_ms is not None:
        payload["elapsed_ms"] = elapsed_ms
    return payload


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def requests_return_immediately() -> bool:
    raw = os.environ.get("POWER_ASYNC", "1").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _poll_budget(primary: bool) -> float:
    if primary:
        return max(0.0, _env_float("POWER_POLL_SEC", 10))
    return max(0.0, _env_float("POWER_FALLBACK_POLL_SEC", 4))


def _poll_interval() -> float:
    return max(0.05, _env_float("POWER_POLL_INTERVAL", 1))


def _require_screen(screen_id: str) -> dict:
    screen = repo.get_screen(screen_id)
    if screen is None:
        raise ValueError("找不到这块屏幕")
    return screen


def diagnostics_map(screen_id: str) -> dict:
    rows = {row["method"]: row for row in repo.list_diagnostics(screen_id)}
    out = {}
    for method in DIAG_METHODS:
        row = rows.get(method)
        if row is None:
            out[method] = {"status": "untested", "detail": "", "tested_at": None}
        else:
            out[method] = {
                "status": row["status"],
                "detail": row["detail"] or "",
                "tested_at": row["tested_at"],
            }
    return out


def probe_screen(screen_id: str) -> dict:
    screen = _require_screen(screen_id)
    lock = _hold()
    try:
        return _probe(screen)
    finally:
        lock.release()


def _probe(screen: dict) -> dict:
    ip = screen.get("tv_ip") or ""
    port = int(screen.get("adb_port") or 5555)
    if not ip:
        repo.set_diag(screen["id"], "ping", "fail", "还没有填写电视 IP")
        repo.set_diag(screen["id"], "adb", "untested", "填写 IP 后才能探测网络调试")
    else:
        ping_ok, ping_detail = adb_client.ping_host(ip)
        tcp_ok = adb_client.tcp_open(ip, port)
        if ping_ok or tcp_ok:
            parts = []
            if ping_ok:
                parts.append("可以 ping 通")
            else:
                parts.append("ping 不通（有些电视禁 ping，这不一定是故障）")
            if tcp_ok:
                parts.append(f"{port} 端口开着")
            else:
                parts.append(f"{port} 端口没开，网络调试可能没打开")
            repo.set_diag(screen["id"], "ping", "ok" if (ping_ok or tcp_ok) else "fail", "；".join(parts))
        else:
            repo.set_diag(screen["id"], "ping", "fail", "ping 不通，ADB 端口也没开")
        adb = adb_client.connect_state(ip, port)
        repo.set_diag(screen["id"], "adb", "ok" if adb.ok else "fail", adb.detail)
        _probe_mitv(screen["id"], ip)
    repo.add_log(screen["id"], "probe", "network", True, "已重新探测网络、ADB 和小米 6095（不会按电源键）")
    return diagnostics_map(screen["id"])


def _probe_mitv(screen_id: str, ip: str) -> None:
    previous = {row["method"]: row for row in repo.list_diagnostics(screen_id)}.get("mitv", {})
    if adb_client.tcp_open(ip, mitv.PORT, timeout=1.0):
        if previous.get("status") == "ok":
            return
        repo.set_diag(screen_id, "mitv", "untested", "6095 端口开着。点「用小米接口打开播放器」才能确认能否拉起应用。")
        return
    repo.set_diag(
        screen_id,
        "mitv",
        "fail",
        "6095 没开。电视亮着时系统桌面通常会开这个端口；深度待机后会关掉，这时无法自动打开播放器。",
    )


def latest_success(screen_id: str) -> dict | None:
    for row in repo.list_logs(screen_id, limit=40):
        if row.get("success") and row.get("method") in {"adb", "wol", "mitv", "app"} and row.get("action") != "probe":
            return row
    return None


def perform(
    screen_id: str,
    action: str,
    *,
    slot_key: str | None = None,
    background: bool = False,
) -> dict:
    _require_screen(screen_id)
    if background and action in {"sleep", "wakeup"} and slot_key is None:
        return _start_background(screen_id, action)
    lock = _hold()
    try:
        return _perform_locked(screen_id, action, slot_key)
    finally:
        lock.release()


def _start_background(screen_id: str, action: str) -> dict:
    lock = _hold()
    diag_method = "adb_sleep" if action == "sleep" else "adb_wakeup"
    repo.set_diag(
        screen_id,
        diag_method,
        "running",
        "正在执行。先读一次电源状态，再按上次生效的方式发送。完成后这里会写上每一步的毫秒数。",
    )

    def job() -> None:
        try:
            _perform_locked(screen_id, action, None)
        except Exception:
            log.exception("background %s failed for %s", action, screen_id)
            repo.set_diag(screen_id, diag_method, "fail", "执行中断。请再试一次。")
            repo.add_log(screen_id, action, "adb", False, "执行中断。请再试一次。")
        finally:
            lock.release()

    threading.Thread(target=job, name=f"power-{screen_id}-{action}", daemon=True).start()
    return {
        "ok": True,
        "skipped": False,
        "pending": True,
        "results": [_result("adb", True, "已开始执行，卡片上会显示每一步的毫秒数")],
    }


def _perform_locked(screen_id: str, action: str, slot_key: str | None) -> dict:
    screen = _require_screen(screen_id)
    if slot_key:
        if slot_key in repo.fired_slots(screen_id):
            return {"ok": True, "skipped": True, "results": []}
        repo.mark_fired(screen_id, slot_key)
        repo.clear_override(screen_id)
        screen = _require_screen(screen_id)
    results = _dispatch(screen, action)
    return {"ok": True, "skipped": False, "results": results}


def _dispatch(screen: dict, action: str) -> list[dict]:
    if action == "sleep":
        repo.set_override(screen["id"], "blackout")
        _enqueue_player(screen, "sleep", "local_sleep", pending=True)
        return [_panel_power(screen, "sleep", "asleep", "adb_sleep")]
    if action == "wakeup":
        repo.clear_override(screen["id"])
        panel = _panel_power(screen, "wakeup", "awake", "adb_wakeup")
        return [panel, _mitv_start(screen, "wakeup", quick=True)]
    if action == "mitv":
        return [_mitv_start(screen, "mitv")]
    if action == "wol":
        return [_wol(screen, "wol")]
    if action == "blackout":
        repo.set_override(screen["id"], "blackout")
        return [_enqueue_player(screen, "blackout", "local_sleep", pending=True)]
    if action == "resume":
        repo.clear_override(screen["id"])
        return [_enqueue_player(screen, "resume", "local_wake", pending=False)]
    if action == "cycle_off":
        return _cycle_off(screen)
    if action == "cycle_on":
        return _cycle_on(screen)
    raise ValueError("不认识的电源动作")


def _adb_key(screen: dict, action: str, key: str, expect: str, diag_method: str) -> dict:
    ip = screen.get("tv_ip") or ""
    port = int(screen.get("adb_port") or 5555)
    if not ip:
        message = "未填写电视 IP，无法使用 ADB"
        repo.add_log(screen["id"], action, "adb", False, message)
        repo.set_diag(screen["id"], diag_method, "fail", message)
        return _result("adb", False, message)
    result = adb_client.keyevent(ip, port, key, expect)
    if result.ok:
        status = "ok"
    elif result.delivered:
        status = "fail"
    else:
        status = "fail"
    repo.set_diag(screen["id"], diag_method, status, result.detail)
    if result.ok:
        repo.set_diag(screen["id"], "adb", "ok", f"已连接 {ip}:{port}")
    repo.add_log(screen["id"], action, "adb", result.ok, result.detail)
    return _result("adb", result.ok, result.detail)


def _wol(screen: dict, action: str) -> dict:
    mac = screen.get("mac") or ""
    if not mac:
        message = "未填写 MAC 地址，无法发送网络唤醒包"
        repo.add_log(screen["id"], action, "wol", False, message)
        repo.set_diag(screen["id"], "wol", "fail", message)
        return _result("wol", False, message)
    try:
        message = wol.send_magic_packet(mac, screen.get("tv_ip"))
    except (ValueError, RuntimeError) as exc:
        message = str(exc)
        repo.add_log(screen["id"], action, "wol", False, message)
        repo.set_diag(screen["id"], "wol", "fail", message)
        return _result("wol", False, message)
    # "sent" is honest: the packet left the NAS. We cannot see the panel.
    repo.set_diag(screen["id"], "wol", "sent", message)
    repo.add_log(screen["id"], action, "wol", True, message)
    return _result("wol", True, message)


def _enqueue_player(screen: dict, action: str, command: str, pending: bool) -> dict:
    repo.enqueue_command(screen["id"], command)
    if command == "local_sleep":
        message = "已通知播放器息屏。若电视仍亮着，会变成黑画面并暂停播放，背光通常还在耗电。"
        if pending:
            repo.set_diag(screen["id"], "blackout", "pending", "指令已下发，等待电视心跳确认")
    else:
        message = "已通知播放器恢复播放。若刚才是深度待机，这条指令要等电视自己醒来才会执行。"
    repo.add_log(screen["id"], action, "app", True, message)
    return _result("app", True, message)


def preferred_method(screen_id: str) -> str:
    """Last confirmed method, else the Xiaomi power key if a field test already proved it."""
    rows = {row["method"]: row for row in repo.list_diagnostics(screen_id)}
    saved = (rows.get("power_method") or {}).get("detail") or ""
    token = saved.split("：", 1)[0].strip()
    if token in POWER_METHODS:
        return token
    mitv_row = rows.get("mitv") or {}
    if mitv_row.get("status") == "ok" and "电源键" in (mitv_row.get("detail") or ""):
        return "mitv_power"
    return "adb_power"


def method_sequence(preferred: str | None) -> list[str]:
    first = preferred if preferred in POWER_METHODS else "adb_power"
    return [first, *[name for name in POWER_METHODS if name != first]]


def _timing_text(steps: list[dict]) -> str:
    parts = [f"{step['name']} {step['ms']}ms" for step in steps]
    total = sum(int(step["ms"]) for step in steps)
    return f"{'，'.join(parts)}。合计 {total}ms。"


def _remember(screen_id: str, method: str, elapsed_ms: int) -> None:
    label = POWER_LABEL.get(method, method)
    repo.set_diag(
        screen_id,
        "power_method",
        "ok",
        f"{method}：下次优先用{label}。上次合计 {elapsed_ms}ms。",
    )


def _state_name(state: str | None) -> str:
    return state or "unknown"


def _trace(
    screen_id: str,
    action: str,
    method: str,
    state_before: str | None,
    state_after: str | None,
    elapsed_ms: int,
    outcome: str,
    note: str = "",
) -> None:
    """INFO line for `docker logs`. The admin card is separate; this is the process log."""
    suffix = f" note={note}" if note else ""
    log.info(
        "power step screen=%s action=%s method=%s state_before=%s state_after=%s elapsed_ms=%s outcome=%s%s",
        screen_id or "-",
        action or "-",
        method,
        _state_name(state_before),
        _state_name(state_after),
        elapsed_ms,
        outcome,
        suffix,
    )


def drive_panel(
    ip: str,
    port: int,
    expect: str,
    preferred: str = "adb_power",
    notify_player: bool = False,
    screen_id: str = "",
    action: str = "",
) -> dict:
    """Change the panel. Toggles are sent only when dumpsys shows the opposite state.

    Connect once. Read power once. Try `preferred` first and poll for about ten
    seconds. Other methods run only if that one does not change the state, and
    each of those gets a shorter poll.
    """
    started = time.monotonic()
    steps: list[dict] = []

    def mark(name: str, began: float, ok: bool) -> None:
        steps.append({"name": name, "ms": int((time.monotonic() - began) * 1000), "ok": ok})

    def finish(success: bool, message: str, used: str | None) -> dict:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        log.info(
            "power done screen=%s action=%s success=%s used=%s elapsed_ms=%s expect=%s",
            screen_id or "-",
            action or "-",
            str(success).lower(),
            used or "-",
            elapsed_ms,
            expect,
        )
        return {
            "success": success,
            "message": message,
            "used": used,
            "steps": steps,
            "elapsed_ms": elapsed_ms,
        }

    if not ip:
        return finish(False, "未填写电视 IP，无法开关屏幕", None)

    session = adb_client.AdbSession(ip, port)

    def notify() -> None:
        if not notify_player or expect != "awake" or not session.ready:
            return
        began_notify = time.monotonic()
        code, _output = session.shell(
            "am", "start", "-n", PLAYER, "--ez", "signage_wake", "true", timeout=4
        )
        mark("通知播放器", began_notify, code == 0)

    began = time.monotonic()
    connected = session.connect(timeout=5)
    mark("连接", began, connected)
    if not connected:
        _trace(screen_id, action, "connect", None, None, steps[-1]["ms"], "failed", session.detail[:160])
        return finish(False, f"连接网络 ADB 失败。{_timing_text(steps)}{session.detail}", None)

    began = time.monotonic()
    state = session.read_power(timeout=12)
    mark("读状态", began, state is not None)
    _trace(
        screen_id,
        action,
        "dumpsys",
        None,
        state,
        steps[-1]["ms"],
        "already" if adb_client.state_matches(state, expect) else "read",
    )
    if adb_client.state_matches(state, expect):
        notify()
        target = "休眠" if expect == "asleep" else "亮屏"
        return finish(True, f"电源状态已经是{target}，没有发送电源键。{_timing_text(steps)}", None)

    if expect == "asleep":
        began = time.monotonic()
        code, _output = session.shell(
            "am", "start", "-n", PLAYER, "--ez", "signage_blackout", "true", timeout=4
        )
        mark("取消常亮", began, code == 0)

    sent_primary = False
    tried_toggle = False
    for method in method_sequence(preferred):
        if method in TOGGLE_METHODS:
            if session.last_state is None:
                began = time.monotonic()
                before_reread = session.last_state
                session.read_power(timeout=12)
                mark("再读状态", began, session.last_state is not None)
                _trace(
                    screen_id,
                    action,
                    "dumpsys",
                    before_reread,
                    session.last_state,
                    steps[-1]["ms"],
                    "reread",
                )
            if adb_client.state_matches(session.last_state, expect):
                notify()
                target = "休眠" if expect == "asleep" else "亮屏"
                return finish(
                    True,
                    f"电源状态已经变为{target}，没有再发电源键。{_timing_text(steps)}",
                    None,
                )
            if not adb_client.toggle_is_safe(session.last_state, expect):
                mark(f"跳过 {POWER_LABEL[method]}", time.monotonic(), False)
                _trace(
                    screen_id,
                    action,
                    method,
                    session.last_state,
                    session.last_state,
                    0,
                    "skipped",
                    "state is not confirmed opposite",
                )
                continue
        state_before = session.last_state
        began = time.monotonic()
        sent, note = _deliver(session, ip, method, expect)
        mark(f"发送 {POWER_LABEL[method]}", began, sent)
        if not sent:
            steps[-1]["note"] = note
            _trace(
                screen_id,
                action,
                method,
                state_before,
                session.last_state,
                steps[-1]["ms"],
                "not_delivered",
                (note or "")[:160],
            )
            continue
        if method in TOGGLE_METHODS:
            tried_toggle = True
        budget = _poll_budget(not sent_primary)
        sent_primary = True
        began = time.monotonic()
        matched, _poll_ms = session.poll_power(expect, budget, _poll_interval())
        # poll_power's own duration is the confirmation time; replace the mark
        # so a slow dumpsys is not counted twice.
        steps.append({"name": f"确认 {POWER_LABEL[method]}", "ms": int((time.monotonic() - began) * 1000), "ok": matched})
        _trace(
            screen_id,
            action,
            method,
            state_before,
            session.last_state,
            steps[-2]["ms"] + steps[-1]["ms"],
            "confirmed" if matched else "unchanged",
        )
        if matched:
            notify()
            label = POWER_LABEL[method]
            first = method == method_sequence(preferred)[0]
            lead = "优先用了" if first else "改用了"
            if method in TOGGLE_METHODS:
                if first:
                    safety = "发送前已确认屏幕状态相反，所以只发了一次电源键。"
                else:
                    safety = "发送前再次确认屏幕状态仍然相反，所以补发了一次电源键。"
                message = f"{lead} {label}。{_timing_text(steps)}{safety}电源状态已经跟着变了。"
            else:
                message = f"{lead} {label}，已经生效。{_timing_text(steps)}电源状态已经跟着变了。"
            return finish(True, message, method)

    if not tried_toggle:
        reason = "因为读不到相反的屏幕状态，没有发送电源开关键，避免误关或误开。"
    else:
        reason = "已确认状态相反后发过电源键，但电源状态没有变化。"
    return finish(
        False,
        f"{_timing_text(steps)}{reason}深度待机且网卡断电时，软件无法再叫醒电视。",
        None,
    )


def _deliver(session: adb_client.AdbSession, ip: str, method: str, expect: str) -> tuple[bool, str]:
    if method == "adb_power":
        code, output = session.shell("input", "keyevent", "KEYCODE_POWER", timeout=5)
        return code == 0, output or "ADB 电源键没有送到"
    if method == "adb_key":
        key = adb_client.KEY_SLEEP if expect == "asleep" else adb_client.KEY_WAKEUP
        code, output = session.shell("input", "keyevent", key, timeout=5)
        return code == 0, output or f"{key} 没有送到"
    if method == "cmd_power":
        verb = "sleep" if expect == "asleep" else "wakeup"
        code, output = session.shell("cmd", "power", verb, timeout=6)
        return code == 0, output or f"cmd power {verb} 没有送到"
    if method == "mitv_power":
        return _mitv_key(ip, "power")
    if method == "mitv_named":
        return _mitv_key(ip, "sleep" if expect == "asleep" else "wakeup")
    return False, "不认识的方式"


def _mitv_key(ip: str, keycode: str) -> tuple[bool, str]:
    if not adb_client.tcp_open(ip, mitv.PORT, timeout=0.4):
        return False, "6095 没开"
    return mitv.send_key(ip, keycode, timeout=1.5)


def _panel_power(screen: dict, action: str, expect: str, diag_method: str) -> dict:
    ip = screen.get("tv_ip") or ""
    port = int(screen.get("adb_port") or 5555)
    if not ip:
        message = "未填写电视 IP，无法开关屏幕"
        repo.add_log(screen["id"], action, "adb", False, message)
        repo.set_diag(screen["id"], diag_method, "fail", message)
        return _result("adb", False, message)
    outcome = drive_panel(
        ip,
        port,
        expect,
        preferred_method(screen["id"]),
        notify_player=expect == "awake",
        screen_id=screen["id"],
        action=action,
    )
    return _finish_panel(
        screen,
        action,
        diag_method,
        outcome["success"],
        outcome["message"],
        used=outcome.get("used"),
        steps=outcome["steps"],
        elapsed_ms=outcome["elapsed_ms"],
    )


def _finish_panel(
    screen: dict,
    action: str,
    diag_method: str,
    success: bool,
    message: str,
    used: str | None = None,
    steps: list[dict] | None = None,
    elapsed_ms: int | None = None,
) -> dict:
    repo.set_diag(screen["id"], diag_method, "ok" if success else "fail", message)
    if success:
        repo.set_diag(screen["id"], "adb", "ok", f"已连接 {screen.get('tv_ip')}:{screen.get('adb_port') or 5555}")
    if success and used:
        _remember(screen["id"], used, elapsed_ms or 0)
        if used == "mitv_power":
            repo.set_diag(screen["id"], "mitv", "ok", message)
    repo.add_log(screen["id"], action, "adb", success, message)
    return _result("adb", success, message, steps, elapsed_ms)


def _cycle_off(screen: dict) -> list[dict]:
    results = [_enqueue_player(screen, "cycle_off", "local_sleep", pending=bool(screen.get("blackout_enabled")))]
    if screen.get("adb_sleep_enabled"):
        results.append(_panel_power(screen, "cycle_off", "asleep", "adb_sleep"))
    else:
        message = "未启用 ADB 休眠，只靠播放器黑屏。屏幕电源不会真正关掉。"
        repo.add_log(screen["id"], "cycle_off", "adb", False, message)
        results.append(_result("adb", False, message))
    return results


def _mitv_start(screen: dict, action: str, quick: bool = False) -> dict:
    ip = screen.get("tv_ip") or ""
    began = time.monotonic()
    if quick and ip and not adb_client.tcp_open(ip, mitv.PORT, timeout=0.4):
        ok, message = False, "6095 没开。电视深度待机后这个端口通常是关的。"
    elif quick:
        ok, message = mitv.open_signage(ip, attempts=1, delay=0, timeout=1.5)
    else:
        ok, message = mitv.open_signage(ip)
    elapsed_ms = int((time.monotonic() - began) * 1000)
    log.info(
        "power step screen=%s action=%s method=mitv_6095 elapsed_ms=%s outcome=%s note=%s",
        screen["id"],
        action,
        elapsed_ms,
        "opened" if ok else "failed",
        message[:160],
    )
    repo.set_diag(screen["id"], "mitv", "ok" if ok else "fail", message)
    repo.add_log(screen["id"], action, "mitv", ok, message)
    return _result("mitv", ok, message)


def _cycle_on(screen: dict) -> list[dict]:
    # WoL first: it is the only packet that might reach a sleeping NIC.
    # ADB next, while the set still answers. Then Xiaomi's 6095 API brings
    # this package forward — HyperOS will not let us replace the system launcher.
    results = []
    if screen.get("wol_enabled"):
        results.append(_wol(screen, "cycle_on"))
    else:
        message = "未启用网络唤醒。"
        repo.add_log(screen["id"], "cycle_on", "wol", False, message)
        results.append(_result("wol", False, message))
    if screen.get("adb_wake_enabled"):
        results.append(_panel_power(screen, "cycle_on", "awake", "adb_wakeup"))
    else:
        message = "未启用 ADB 唤醒。"
        repo.add_log(screen["id"], "cycle_on", "adb", False, message)
        results.append(_result("adb", False, message))
    results.append(_mitv_start(screen, "cycle_on", quick=True))
    results.append(_enqueue_player(screen, "cycle_on", "local_wake", pending=False))
    return results


def note_heartbeat(screen_id: str, mode: str | None, device_admin: bool | None) -> None:
    if device_admin is True:
        repo.set_diag(screen_id, "device_admin", "ok", "播放器已是设备管理员，可以尝试本机息屏")
    elif device_admin is False:
        current = diagnostics_map(screen_id).get("device_admin", {})
        if current.get("status") != "fail":
            repo.set_diag(screen_id, "device_admin", "untested", "播放器还没有设备管理员权限")
    if mode in {"blackout", "asleep"}:
        repo.set_diag(screen_id, "blackout", "ok", "电视心跳确认已进入黑屏或息屏")


def scheduler_tick(now: datetime | None = None) -> list[dict]:
    moment = now or datetime.now(get_settings().tz)
    grace = get_settings().power_grace_sec
    planned: list[tuple[str, str, str, int]] = []
    for screen in repo.list_screens():
        schedules = repo.list_schedules(screen["id"])
        today = next((row for row in schedules if int(row["weekday"]) == iso_weekday(moment)), None)
        if today is None:
            continue
        try:
            transitions = plan_transitions(
                moment,
                enabled=bool(today.get("enabled")),
                on_time=parse_hhmm(today.get("on_time")),
                off_time=parse_hhmm(today.get("off_time")),
                fired=repo.fired_slots(screen["id"]),
                grace_seconds=grace,
            )
        except ValueError:
            log.warning("skip screen %s because a schedule time is invalid", screen["id"])
            continue
        for transition in transitions:
            action = "cycle_on" if transition.kind == "on" else "cycle_off"
            late_ms = max(0, int((moment - transition.at).total_seconds() * 1000))
            planned.append((screen["id"], action, transition.slot_key, late_ms))
    outcomes = []
    for screen_id, action, slot_key, late_ms in planned:
        log.info(
            "power schedule due screen=%s action=%s slot=%s late_ms=%s",
            screen_id,
            action,
            slot_key,
            late_ms,
        )
        try:
            outcome = perform(screen_id, action, slot_key=slot_key)
        except BusyError:
            log.info("power schedule skipped screen=%s action=%s outcome=busy", screen_id, action)
            continue
        except Exception:
            log.exception("power schedule failed screen=%s action=%s", screen_id, action)
            continue
        outcome["screen_id"] = screen_id
        outcome["action"] = action
        outcomes.append(outcome)
        log.info(
            "power schedule done screen=%s action=%s slot=%s late_ms=%s skipped=%s",
            screen_id,
            action,
            slot_key,
            late_ms,
            str(bool(outcome.get("skipped"))).lower(),
        )
    return outcomes
