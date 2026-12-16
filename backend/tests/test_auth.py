import pytest
from fastapi.testclient import TestClient

from app import auth
from app.db import connect
from app.main import create_app
from tests.helpers import ADMIN_PASSWORD, HEADERS, TV_HEADERS, login


@pytest.mark.parametrize(
    "password,token,field",
    [
        ("", "player-test-token", "ADMIN_PASSWORD"),
        ("  12345678901234  ", "player-test-token", "ADMIN_PASSWORD"),
        (" Change-Me-Please ", "player-test-token", "ADMIN_PASSWORD"),
        (ADMIN_PASSWORD, "   ", "TV_API_TOKEN"),
        (ADMIN_PASSWORD, "中文令牌", "TV_API_TOKEN"),
        (ADMIN_PASSWORD, "first\nsecond", "TV_API_TOKEN"),
        (ADMIN_PASSWORD, f" {ADMIN_PASSWORD} ", "TV_API_TOKEN"),
    ],
)
def test_invalid_credentials_stop_startup(tmp_path, monkeypatch, password, token, field):
    db = tmp_path / "test.db"
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DB_PATH", str(db))
    monkeypatch.setenv("ADMIN_PASSWORD", password)
    monkeypatch.setenv("TV_API_TOKEN", token)
    with pytest.raises(ValueError, match=field) as error:
        with TestClient(create_app()):
            pytest.fail("Invalid configuration was accepted")
    assert not db.exists()
    for value in (password.strip(), token.strip()):
        if value:
            assert value not in str(error.value)


def test_player_requires_header_and_configured_token(client, monkeypatch):
    path = "/api/tv/sync"
    assert client.get(path, params={"token": TV_HEADERS["X-TV-Token"]}).status_code == 401
    assert client.get(path, headers=TV_HEADERS).status_code == 200
    monkeypatch.delenv("TV_API_TOKEN")
    assert client.get(path, headers=TV_HEADERS).status_code == 401
    assert client.get(path).status_code == 401


@pytest.mark.parametrize(
    "scheme,force,secure", [("http", False, False), ("https", False, True), ("http", True, True)]
)
def test_session_cookie_and_logout(client, monkeypatch, scheme, force, secure):
    monkeypatch.setenv("SESSION_COOKIE_SECURE", str(force))
    base = f"{scheme}://testserver"
    response = client.post(f"{base}/api/login", json={"password": ADMIN_PASSWORD}, headers=HEADERS)
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert ("secure" in cookie.split("; ")[1:]) is secure
    token = client.cookies.get(auth.COOKIE)
    if secure:
        assert client.get("http://testserver/api/me").status_code == 401
        base = "https://testserver"
    assert client.get(f"{base}/api/me").status_code == 200
    logout = client.post(f"{base}/api/logout", headers=HEADERS)
    assert logout.status_code == 200
    assert "max-age=0" in logout.headers["set-cookie"].lower()
    assert client.get(f"{base}/api/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_account_backoff_is_shared_bounded_and_expires(client, monkeypatch):
    now = 1000
    monkeypatch.setattr(auth, "time", lambda: now)
    with connect() as conn:
        conn.executemany(
            "INSERT INTO login_failures (source, failed_at) VALUES (?, ?)",
            [(b"other", now)] * (auth._ACCOUNT_LIMIT + 10),
        )
    with TestClient(create_app()) as other:
        limited = other.post("/api/login", json={"password": ADMIN_PASSWORD}, headers=HEADERS)
        assert limited.status_code == 429
        assert limited.headers["Retry-After"] == str(auth._MAX_BACKOFF)
    now += auth._MAX_BACKOFF - 1
    retry = client.post("/api/login", json={"password": ADMIN_PASSWORD}, headers=HEADERS)
    assert retry.status_code == 429
    assert retry.headers["Retry-After"] == "1"
    now += 1
    login(client)


def test_success_resets_source_failures(client):
    assert client.post("/api/login", json={"password": "wrong"}, headers=HEADERS).status_code == 401
    login(client)
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM login_failures").fetchone()[0] == 0
