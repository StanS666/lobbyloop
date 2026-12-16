"""Password login with an HttpOnly cookie. The password itself is only in the environment."""

from __future__ import annotations

import hmac
import time
from collections import defaultdict

from fastapi import HTTPException, Request, Response

from app.config import get_settings
from app.repo import create_session, delete_session, session_valid

_failures: dict[str, list[float]] = defaultdict(list)
_WINDOW = 600
_LIMIT = 12
COOKIE = "lobbyloop_session"


def client_ip(request: Request) -> str:
    if request.client is None:
        return "unknown"
    return request.client.host or "unknown"


def _too_many(ip: str) -> bool:
    now = time.time()
    recent = [stamp for stamp in _failures.get(ip, []) if now - stamp < _WINDOW]
    _failures[ip] = recent
    return len(recent) >= _LIMIT


def _record_failure(ip: str) -> None:
    _failures[ip].append(time.time())


def reset_rate_limit() -> None:
    _failures.clear()


def login(password: str, ip: str) -> str:
    settings = get_settings()
    if _too_many(ip):
        raise HTTPException(status_code=429, detail="尝试次数过多，请十分钟后再试")
    expected = settings.admin_password
    if not expected or not hmac.compare_digest(password.encode(), expected.encode()):
        _record_failure(ip)
        raise HTTPException(status_code=401, detail="密码不正确")
    return create_session(settings.session_days)


def token_from(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.cookies.get(COOKIE, "")


def require_admin(request: Request) -> None:
    path = request.url.path
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and path.startswith("/api/") and not path.startswith("/api/tv/"):
        if request.headers.get("x-requested-with") != "signage":
            raise HTTPException(status_code=403, detail="缺少管理请求头")
    token = token_from(request)
    if not token or not session_valid(token):
        raise HTTPException(status_code=401, detail="请先登录")


def set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        samesite="lax",
        max_age=settings.session_days * 86400,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/")


def logout(request: Request) -> None:
    delete_session(token_from(request))


def require_tv(request: Request) -> None:
    expected = get_settings().tv_api_token
    if not expected:
        return
    provided = request.headers.get("x-tv-token", "") or request.query_params.get("token", "")
    if not hmac.compare_digest(provided.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="播放器令牌不正确")
