"""Wall-clock rules shared with the Android player.

Weekday is Monday=0 … Sunday=6, matching datetime.isoweekday()-1.
Time windows are half-open [start, end). Empty bounds mean all day.
Equal bounds also mean all day, so a zero-length window cannot blank the screen.
If start > end, the window crosses midnight.
Dates are inclusive civil dates. The server and the TV must use the same timezone
(default Asia/Shanghai). Hardware power edges are a separate grace-window check;
the play/blackout decision is continuous and does not depend on catching the edge.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta


ALL_WEEKDAYS = [0, 1, 2, 3, 4, 5, 6]


@dataclass(frozen=True)
class ItemRule:
    start_date: date | None
    end_date: date | None
    window_start: time | None
    window_end: time | None
    weekdays: tuple[int, ...]


@dataclass(frozen=True)
class Transition:
    kind: str  # "on" or "off"
    slot_key: str
    at: datetime


def parse_hhmm(value: str | None) -> time | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    parts = text.split(":")
    if len(parts) < 2:
        raise ValueError("时间格式应为 HH:MM")
    try:
        hour = int(parts[0])
        minute = int(parts[1])
    except ValueError as exc:
        raise ValueError("时间格式应为 HH:MM") from exc
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("时间超出范围")
    return time(hour, minute)


def format_hhmm(value: time | None) -> str:
    if value is None:
        return ""
    return f"{value.hour:02d}:{value.minute:02d}"


def parse_date(value: str | None) -> date | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError as exc:
        raise ValueError("日期格式应为 YYYY-MM-DD") from exc


def parse_weekdays(value: str | list | tuple | None) -> tuple[int, ...]:
    # Missing or blank means every day. An explicit empty list is empty so the
    # admin API can reject "no weekday selected" instead of silently playing daily.
    if value is None:
        return tuple(ALL_WEEKDAYS)
    if isinstance(value, str):
        if value.strip() == "":
            return tuple(ALL_WEEKDAYS)
        parts = [p.strip() for p in value.split(",") if p.strip() != ""]
    else:
        parts = list(value)
    if not parts:
        return tuple()
    out: list[int] = []
    for part in parts:
        try:
            number = int(part)
        except (TypeError, ValueError) as exc:
            raise ValueError("星期应为 0（周一）到 6（周日）") from exc
        if number < 0 or number > 6:
            raise ValueError("星期应为 0（周一）到 6（周日）")
        if number not in out:
            out.append(number)
    return tuple(out)


def weekdays_csv(days: tuple[int, ...] | list[int]) -> str:
    return ",".join(str(d) for d in days)


def iso_weekday(moment: datetime) -> int:
    return moment.isoweekday() - 1


def time_in_window(now_t: time, start: time | None, end: time | None) -> bool:
    if start is None or end is None:
        return True
    # Ignore seconds so "10:00:30" still belongs to a 10:00 window.
    current = time(now_t.hour, now_t.minute)
    if start == end:
        return True
    if start < end:
        return start <= current < end
    return current >= start or current < end


def date_in_range(day: date, start: date | None, end: date | None) -> bool:
    if start and day < start:
        return False
    if end and day > end:
        return False
    return True


def item_in_prefetch(rule: ItemRule, today: date, prefetch_days: int) -> bool:
    """Keep upcoming campaign files in the payload so the TV can cache them."""
    if rule.end_date and rule.end_date < today:
        return False
    horizon = today + timedelta(days=prefetch_days)
    if rule.start_date and rule.start_date > horizon:
        return False
    return True


def item_active(rule: ItemRule, now: datetime) -> bool:
    if not date_in_range(now.date(), rule.start_date, rule.end_date):
        return False
    if rule.weekdays and iso_weekday(now) not in rule.weekdays:
        return False
    return time_in_window(now.time(), rule.window_start, rule.window_end)


def power_should_play(enabled: bool, on_time: time | None, off_time: time | None, now_t: time) -> bool:
    """A disabled day, or a day without both times, plays all day."""
    if not enabled:
        return True
    if on_time is None or off_time is None:
        return True
    if on_time == off_time:
        return True
    return time_in_window(now_t, on_time, off_time)


def resolve_power_mode(
    *,
    override_mode: str | None,
    blackout_enabled: bool,
    should_play: bool,
) -> tuple[str, str]:
    """Return (mode, source).

    mode is what the TV should show: play or blackout.
    When blackout is disabled, an off-window does not hide the picture; the
    scheduler may still try a real sleep key. If that key fails, playback continues.
    """
    if override_mode in {"play", "blackout"}:
        return override_mode, "override"
    if should_play:
        return "play", "schedule"
    if blackout_enabled:
        return "blackout", "schedule"
    return "play", "schedule_no_blackout"


def delay_until_next_minute(now: datetime, slack_seconds: float = 0.25) -> float:
    """Seconds until just after the next clock minute.

    A 21:00 schedule should be seen at 21:00:00.25, not on whatever phase a
    30s sleep happened to have.
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    slack = max(0.0, slack_seconds)
    target = now.replace(second=0, microsecond=0) + timedelta(minutes=1, seconds=slack)
    return max(0.05, (target - now).total_seconds())


def scheduler_wait_seconds(now: datetime, interval_sec: int, slack_seconds: float = 0.25) -> float:
    """Sleep until the next minute, and also at least every `interval_sec`.

    The wait never crosses a minute boundary, so an edge at HH:MM is picked up
    within `slack_seconds` of that minute even when the poll interval is 30s.
    """
    until_minute = delay_until_next_minute(now, slack_seconds)
    interval = float(interval_sec) if interval_sec and interval_sec > 0 else until_minute
    return min(interval, until_minute)


def crossed_minute(started: datetime, finished: datetime) -> bool:
    """True when a tick was still running as the clock entered a new minute."""
    if (finished - started) >= timedelta(minutes=1):
        return True
    return (finished.year, finished.month, finished.day, finished.hour, finished.minute) != (
        started.year,
        started.month,
        started.day,
        started.hour,
        started.minute,
    )


def plan_transitions(
    now: datetime,
    *,
    enabled: bool,
    on_time: time | None,
    off_time: time | None,
    fired: set[str],
    grace_seconds: int,
) -> list[Transition]:
    """Fire each on/off edge once, including a short catch-up if the tick is late.

    `now` must be timezone-aware. Yesterday is included so a grace window that
    crosses midnight (23:59 scheduled, tick at 00:00) still fires. Edges hours
    in the past do not fire; the TV poll applies blackout without them.
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    if not enabled or on_time is None or off_time is None or on_time == off_time:
        return []
    grace = timedelta(seconds=max(0, grace_seconds))
    found: list[Transition] = []
    for day in (now.date() - timedelta(days=1), now.date()):
        for kind, clock in (("on", on_time), ("off", off_time)):
            moment = datetime.combine(day, clock, tzinfo=now.tzinfo)
            slot_key = f"{day.isoformat()}:{kind}:{clock.strftime('%H:%M')}"
            if slot_key in fired:
                continue
            if moment <= now < moment + grace:
                found.append(Transition(kind=kind, slot_key=slot_key, at=moment))
    return found


def next_power_event(schedules: list[dict], now: datetime) -> dict | None:
    """Next future on or off edge within 8 days. Used by the admin UI only."""
    candidates: list[tuple[datetime, str]] = []
    by_day = {int(row["weekday"]): row for row in schedules}
    for offset in range(0, 8):
        day = now.date() + timedelta(days=offset)
        row = by_day.get(day.isoweekday() - 1)
        if not row or not row.get("enabled"):
            continue
        try:
            on_time = parse_hhmm(row.get("on_time"))
            off_time = parse_hhmm(row.get("off_time"))
        except ValueError:
            continue
        if on_time is None or off_time is None or on_time == off_time:
            continue
        for kind, clock in (("on", on_time), ("off", off_time)):
            moment = datetime.combine(day, clock, tzinfo=now.tzinfo)
            if moment > now:
                candidates.append((moment, kind))
    if not candidates:
        return None
    moment, kind = min(candidates, key=lambda item: item[0])
    return {"kind": kind, "at": moment.isoformat(timespec="minutes")}
