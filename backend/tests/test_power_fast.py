"""Fast power path: one state read, the remembered toggle first, no blind keys."""

import logging
import threading
import time

from app import adb_client
from app.power_control import method_sequence, preferred_method
from tests.helpers import HEADERS, login


def _arm(client, ip="192.0.2.20"):
    saved = client.put(
        "/api/screens/main",
        json={
            "name": "默认屏幕",
            "tv_ip": ip,
            "mac": "02:00:00:00:00:01",
            "adb_port": 5555,
            "wol_enabled": False,
            "adb_sleep_enabled": True,
            "adb_wake_enabled": True,
            "blackout_enabled": True,
            "notes": "",
        },
        headers=HEADERS,
    )
    assert saved.status_code == 200, saved.text


def test_power_steps_are_written_to_the_process_log(client, caplog):
    caplog.set_level(logging.INFO, logger="signage.power")
    login(client)
    _arm(client)
    slept = client.post("/api/screens/main/power", json={"action": "sleep"}, headers=HEADERS)
    assert slept.status_code == 200, slept.text
    text = caplog.text
    assert "method=dumpsys" in text
    assert "state_after=awake" in text
    assert "method=adb_power" in text
    assert "state_before=awake" in text
    assert "state_after=asleep" in text
    assert "elapsed_ms=" in text
    assert "outcome=confirmed" in text
    assert "power done" in text
    assert "screen=main" in text
    assert "action=sleep" in text


def test_poll_stops_on_the_first_matching_read():
    class Stub:
        calls = 0
        last_state = None

        def read_power(self, timeout=12):
            self.calls += 1
            self.last_state = "asleep"
            return "asleep"

    stub = Stub()
    ok, elapsed = adb_client.AdbSession.poll_power(stub, "asleep", 10, 1)
    assert ok is True
    assert stub.calls == 1
    assert elapsed < 500


def test_method_order_puts_the_remembered_one_first():
    assert method_sequence("mitv_power") == [
        "mitv_power",
        "adb_power",
        "cmd_power",
        "adb_key",
        "mitv_named",
    ]
    assert method_sequence("nope")[0] == "adb_power"


def test_field_note_remembers_the_xiaomi_power_key(client):
    from app import repo

    login(client)
    repo.set_diag(
        "main",
        "mitv",
        "ok",
        "发送前已确认屏幕状态相反，所以用了一次小米电源键。电源状态已经跟着变了。",
    )
    assert preferred_method("main") == "mitv_power"


def test_already_asleep_does_not_send_a_toggle(client, tmp_path):
    login(client)
    _arm(client)
    (tmp_path / "adb-state").write_text("Asleep", encoding="utf-8")
    slept = client.post("/api/screens/main/power", json={"action": "sleep"}, headers=HEADERS)
    assert slept.status_code == 200, slept.text
    body = slept.json()["results"][0]
    assert body["success"] is True
    assert "没有发送电源键" in body["message"]
    log = (tmp_path / "adb.log").read_text(encoding="utf-8")
    assert "KEYCODE_POWER" not in log
    assert "cmd power sleep" not in log


def test_unknown_state_never_sends_the_power_key(client, monkeypatch, tmp_path):
    login(client)
    _arm(client)
    monkeypatch.setenv("ADB_FAKE_WAKE", "")
    slept = client.post("/api/screens/main/power", json={"action": "sleep"}, headers=HEADERS)
    assert slept.status_code == 200, slept.text
    log = (tmp_path / "adb.log").read_text(encoding="utf-8")
    assert "KEYCODE_POWER" not in log
    assert "跳过 ADB 电源键" in slept.json()["results"][0]["message"]
    assert slept.json()["results"][0]["success"] is True
    assert "cmd power" in log


def test_failed_power_key_falls_back_and_is_remembered(client, monkeypatch, tmp_path):
    login(client)
    _arm(client)
    monkeypatch.setenv("ADB_IGNORE_POWER", "1")
    monkeypatch.setenv("POWER_POLL_SEC", "0.25")
    monkeypatch.setenv("POWER_FALLBACK_POLL_SEC", "0.15")
    monkeypatch.setenv("POWER_POLL_INTERVAL", "0.05")
    slept = client.post("/api/screens/main/power", json={"action": "sleep"}, headers=HEADERS)
    assert slept.status_code == 200, slept.text
    message = slept.json()["results"][0]["message"]
    assert slept.json()["results"][0]["success"] is True
    assert "改用了 cmd power" in message
    assert "ms" in message
    log = (tmp_path / "adb.log").read_text(encoding="utf-8")
    assert "KEYCODE_POWER" in log
    assert "cmd power sleep" in log
    detail = client.get("/api/screens/main", headers=HEADERS).json()
    assert detail["diagnostics"]["power_method"]["detail"].startswith("cmd_power")


def test_second_sleep_tries_the_remembered_key_only(client, tmp_path):
    login(client)
    _arm(client)
    first = client.post("/api/screens/main/power", json={"action": "sleep"}, headers=HEADERS)
    assert first.json()["results"][0]["success"] is True
    (tmp_path / "adb-state").write_text("Awake", encoding="utf-8")
    second = client.post("/api/screens/main/power", json={"action": "sleep"}, headers=HEADERS)
    assert second.json()["results"][0]["success"] is True
    log = (tmp_path / "adb.log").read_text(encoding="utf-8")
    assert log.count("KEYCODE_POWER") == 2
    assert "cmd power sleep" not in log
    assert "优先用了 ADB 电源键" in second.json()["results"][0]["message"]


def test_admin_sleep_returns_before_the_panel_finishes(client, monkeypatch):
    from app import power_control

    monkeypatch.setenv("POWER_ASYNC", "1")
    release = threading.Event()
    started = threading.Event()
    original = power_control._panel_power

    def slow(screen, action, expect, diag_method):
        started.set()
        assert release.wait(3)
        return original(screen, action, expect, diag_method)

    monkeypatch.setattr(power_control, "_panel_power", slow)
    login(client)
    _arm(client)
    try:
        began = time.perf_counter()
        response = client.post("/api/screens/main/power", json={"action": "sleep"}, headers=HEADERS)
        elapsed = time.perf_counter() - began
        assert response.status_code == 200, response.text
        assert response.json()["pending"] is True
        assert elapsed < 0.8
        assert response.json()["detail"]["diagnostics"]["adb_sleep"]["status"] == "running"
        assert started.wait(1)
    finally:
        release.set()
    deadline = time.time() + 3
    status = ""
    while time.time() < deadline:
        detail = client.get("/api/screens/main", headers=HEADERS).json()
        status = detail["diagnostics"]["adb_sleep"]["status"]
        if status == "ok":
            assert "ms" in detail["diagnostics"]["adb_sleep"]["detail"]
            return
        time.sleep(0.05)
    raise AssertionError(status)
