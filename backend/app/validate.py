"""Input checks. Messages are Simplified Chinese because the admin UI shows them."""

from __future__ import annotations

import re

from app.schedule import parse_date, parse_hhmm, parse_weekdays

_SCREEN_ID = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
_HOST = re.compile(r"^[A-Za-z0-9.\-]{1,253}$")


def screen_id(value: str) -> str:
    text = (value or "").strip().lower()
    if not _SCREEN_ID.match(text):
        raise ValueError("屏幕编号只能用小写字母、数字和短横线，并以字母开头，例如 main")
    return text


def required_name(value: str, label: str = "名称") -> str:
    text = (value or "").strip()
    if not text:
        raise ValueError(f"请填写{label}")
    if len(text) > 80:
        raise ValueError(f"{label}请控制在 80 字以内")
    return text


def optional_host(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if not _HOST.match(text):
        raise ValueError("IP 地址格式不正确")
    return text


def normalize_mac(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    hexdigits = re.sub(r"[^0-9a-fA-F]", "", text)
    if len(hexdigits) != 12:
        raise ValueError("MAC 地址应为 12 位十六进制，例如 02:00:00:00:00:01")
    lowered = hexdigits.lower()
    return ":".join(lowered[i : i + 2] for i in range(0, 12, 2))


def adb_port(value) -> int:
    if value is None or value == "":
        return 5555
    try:
        port = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("ADB 端口必须是数字") from exc
    if port < 1 or port > 65535:
        raise ValueError("ADB 端口超出范围")
    return port


def optional_bounded_int(value, label: str, minimum: int, maximum: int) -> int | None:
    if value is None or value == "":
        return None
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label}必须是整数") from exc
    if number < minimum or number > maximum:
        raise ValueError(f"{label}超出范围")
    return number


def priority_value(value) -> int:
    number = optional_bounded_int(0 if value is None or value == "" else value, "优先级", -20, 100)
    return 0 if number is None else number


def notes_text(value: str | None) -> str:
    text = (value or "").strip()
    if len(text) > 500:
        raise ValueError("备注请控制在 500 字以内")
    return text


def date_pair(start_raw, end_raw) -> tuple[str | None, str | None]:
    start = parse_date(None if start_raw in ("", None) else str(start_raw))
    end = parse_date(None if end_raw in ("", None) else str(end_raw))
    if start and end and end < start:
        raise ValueError("结束日期不能早于开始日期")
    return (start.isoformat() if start else None, end.isoformat() if end else None)


def window_pair(start_raw, end_raw) -> tuple[str | None, str | None]:
    start_blank = start_raw in ("", None)
    end_blank = end_raw in ("", None)
    if start_blank != end_blank:
        raise ValueError("时段需要同时填写开始和结束，或都留空")
    start = parse_hhmm(None if start_blank else str(start_raw))
    end = parse_hhmm(None if end_blank else str(end_raw))
    if start is None or end is None:
        return None, None
    return (f"{start.hour:02d}:{start.minute:02d}", f"{end.hour:02d}:{end.minute:02d}")


def weekdays_or_all(value) -> str:
    days = parse_weekdays(value)
    if not days:
        raise ValueError("请至少选择一个星期")
    return ",".join(str(day) for day in days)
