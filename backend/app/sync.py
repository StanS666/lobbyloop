"""Build the JSON document the TV polls. Revision ignores clock and one-shot commands."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime

from app.config import get_settings
from app.db import now_iso
from app.repo import load_playback
from app.schedule import (
    ItemRule,
    date_in_range,
    iso_weekday,
    item_active,
    item_in_prefetch,
    next_power_event,
    parse_date,
    parse_hhmm,
    parse_weekdays,
    power_should_play,
    resolve_power_mode,
)


def _filled_schedules(rows: list[dict]) -> list[dict]:
    by_day = {int(row["weekday"]): row for row in rows}
    filled = []
    for weekday in range(7):
        row = by_day.get(weekday)
        if row is None:
            filled.append({"weekday": weekday, "enabled": False, "on_time": "", "off_time": ""})
        else:
            filled.append(
                {
                    "weekday": weekday,
                    "enabled": bool(row.get("enabled")),
                    "on_time": row.get("on_time") or "",
                    "off_time": row.get("off_time") or "",
                }
            )
    return filled


def power_view(screen: dict, schedules: list[dict], now: datetime) -> dict:
    today = next((row for row in schedules if int(row["weekday"]) == iso_weekday(now)), None)
    if today is None:
        should_play = True
    else:
        should_play = power_should_play(
            bool(today.get("enabled")),
            parse_hhmm(today.get("on_time")),
            parse_hhmm(today.get("off_time")),
            now.time(),
        )
    mode, source = resolve_power_mode(
        override_mode=screen.get("override_mode"),
        blackout_enabled=bool(screen.get("blackout_enabled")),
        should_play=should_play,
    )
    return {
        "mode": mode,
        "source": source,
        "schedule_playing": should_play,
        "blackout_enabled": bool(screen.get("blackout_enabled")),
        "schedule": _filled_schedules(schedules),
    }


def _rules_for(row: dict) -> tuple[ItemRule, ItemRule]:
    """Playlist date range and item rule. Item weekdays/window live on the item rule."""
    playlist_rule = ItemRule(
        start_date=parse_date(row.get("playlist_start")),
        end_date=parse_date(row.get("playlist_end")),
        window_start=None,
        window_end=None,
        weekdays=tuple(range(7)),
    )
    item_rule = ItemRule(
        start_date=parse_date(row.get("start_date")),
        end_date=parse_date(row.get("end_date")),
        window_start=parse_hhmm(row.get("window_start")),
        window_end=parse_hhmm(row.get("window_end")),
        weekdays=parse_weekdays(row.get("weekdays")),
    )
    return playlist_rule, item_rule


def build_sync(screen_id: str, now: datetime | None = None) -> dict | None:
    bundle = load_playback(screen_id)
    if bundle is None:
        return None
    settings = get_settings()
    moment = now or datetime.now(settings.tz)
    screen = bundle["screen"]
    power = power_view(screen, bundle["schedules"], moment)
    exclusive_active = False
    prepared: list[dict] = []
    for row in bundle["items"]:
        playlist_rule, item_rule = _rules_for(row)
        if not item_in_prefetch(playlist_rule, moment.date(), settings.prefetch_days):
            continue
        if not item_in_prefetch(item_rule, moment.date(), settings.prefetch_days):
            continue
        playlist_today = date_in_range(moment.date(), playlist_rule.start_date, playlist_rule.end_date)
        active = playlist_today and item_active(item_rule, moment)
        if active and row.get("exclusive"):
            exclusive_active = True
        prepared.append(
            {
                "item_id": row["id"],
                "media_id": row["media_id"],
                "kind": row["kind"],
                "name": row["original_name"],
                "url": f"/api/tv/media/{row['media_id']}",
                "sha256": row["sha256"],
                "size_bytes": row["size_bytes"],
                "width": row.get("width"),
                "height": row.get("height"),
                "duration_ms": row.get("duration_ms"),
                "duration_sec": row.get("duration_sec"),
                "active": active,
                "exclusive": bool(row.get("exclusive")),
                "start_date": row.get("start_date") or None,
                "end_date": row.get("end_date") or None,
                "window_start": row.get("window_start") or None,
                "window_end": row.get("window_end") or None,
                "weekdays": list(parse_weekdays(row.get("weekdays"))),
                "playlist_start": row.get("playlist_start") or None,
                "playlist_end": row.get("playlist_end") or None,
                "playlist_name": row["playlist_name"],
                "priority": row["priority"],
            }
        )
    if exclusive_active:
        for item in prepared:
            if item["active"] and not item["exclusive"]:
                item["active"] = False
    revision_blob = {
        "items": prepared,
        "power_mode": power["mode"],
        "power_source": power["source"],
        "schedule": power["schedule"],
    }
    revision = hashlib.sha256(
        json.dumps(revision_blob, ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()[:16]
    return {
        "screen_id": screen["id"],
        "screen_name": screen["name"],
        "timezone": settings.timezone_name,
        "server_time": moment.isoformat(timespec="seconds"),
        "revision": revision,
        "poll_interval_sec": 60,
        "default_image_duration": settings.default_image_duration,
        "power": power,
        "commands": [
            {"id": row["id"], "type": row["type"], "created_at": row["created_at"]}
            for row in bundle["commands"]
        ],
        "items": prepared,
        "next_event": next_power_event(bundle["schedules"], moment),
    }


def server_clock() -> dict:
    settings = get_settings()
    moment = datetime.now(settings.tz)
    return {
        "timezone": settings.timezone_name,
        "server_time": moment.isoformat(timespec="seconds"),
        "stored_at": now_iso(),
    }
