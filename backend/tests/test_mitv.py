from app.adb_client import toggle_is_safe
from app.mitv import alive_url, key_url, open_signage, start_url
from tests.helpers import HEADERS, login


def test_xiaomi_urls_use_the_hyperos_form():
    assert alive_url("192.0.2.20") == "http://192.0.2.20:6095/request?action=isalive"
    start = start_url("192.0.2.20", "org.lobbyloop.player")
    assert "action=startapp&&type=packagename" in start
    assert start.endswith("packagename=org.lobbyloop.player")


def test_power_toggle_only_when_state_is_known_opposite():
    assert toggle_is_safe("awake", "asleep") is True
    assert toggle_is_safe("asleep", "awake") is True
    assert toggle_is_safe(None, "asleep") is False
    assert toggle_is_safe(None, "awake") is False
    assert toggle_is_safe("awake", "awake") is False
    assert "keyevent&&keycode=power" in key_url("192.0.2.21", "power")


def test_open_signage_reports_success_without_a_tv(monkeypatch):
    seen = []

    def fake_get(url, timeout=2.5):
        seen.append(url)
        return 200, "ok"

    monkeypatch.setattr("app.mitv.http_get", fake_get)
    ok, detail = open_signage("192.0.2.20")
    assert ok is True
    assert "org.lobbyloop.player" in detail
    assert any("isalive" in url for url in seen)
    assert any("startapp&&type=packagename" in url for url in seen)


def test_admin_can_test_mitv_and_remember_success(client, monkeypatch):
    login(client)
    monkeypatch.setattr("app.mitv.http_get", lambda url, timeout=2.5: (200, "ok"))
    saved = client.put(
        "/api/screens/main",
        json={
            "name": "默认屏幕",
            "tv_ip": "192.0.2.20",
            "mac": "02:00:00:00:00:01",
            "adb_port": 5555,
            "wol_enabled": True,
            "adb_sleep_enabled": True,
            "adb_wake_enabled": True,
            "blackout_enabled": True,
            "notes": "",
        },
        headers=HEADERS,
    )
    assert saved.status_code == 200, saved.text
    opened = client.post("/api/screens/main/power", json={"action": "mitv"}, headers=HEADERS)
    assert opened.status_code == 200, opened.text
    body = opened.json()
    assert body["results"][0]["success"] is True
    assert body["detail"]["diagnostics"]["mitv"]["status"] == "ok"
    assert body["detail"]["last_success"]["method"] == "mitv"
    assert body["detail"]["screen"]["tv_ip"] == "192.0.2.20"
