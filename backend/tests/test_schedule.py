from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.schedule import (
    ItemRule,
    crossed_minute,
    date_in_range,
    item_active,
    item_in_prefetch,
    parse_weekdays,
    plan_transitions,
    power_should_play,
    resolve_power_mode,
    scheduler_wait_seconds,
    time_in_window,
)

TZ = ZoneInfo("Asia/Shanghai")


def test_time_window_edges_and_overnight():
    assert time_in_window(time(9, 0), None, None) is True
    assert time_in_window(time(10, 0), time(10, 0), time(10, 0)) is True
    assert time_in_window(time(12, 0), time(10, 0), time(18, 0)) is True
    assert time_in_window(time(18, 0), time(10, 0), time(18, 0)) is False
    assert time_in_window(time(1, 0), time(22, 0), time(6, 0)) is True
    assert time_in_window(time(12, 0), time(22, 0), time(6, 0)) is False


def test_dates_are_inclusive_and_prefetch_horizon():
    assert date_in_range(date(2026, 12, 25), date(2026, 12, 25), date(2026, 12, 26))
    assert not date_in_range(date(2026, 12, 27), date(2026, 12, 25), date(2026, 12, 26))
    holiday = ItemRule(date(2026, 12, 1), date(2026, 12, 31), None, None, tuple(range(7)))
    assert item_in_prefetch(holiday, date(2026, 11, 28), 7) is True
    assert item_in_prefetch(holiday, date(2026, 11, 1), 7) is False
    ended = ItemRule(date(2026, 1, 1), date(2026, 1, 2), None, None, tuple(range(7)))
    assert item_in_prefetch(ended, date(2026, 11, 12), 7) is False


def test_item_active_respects_weekday_and_clock():
    # 2026-11-12 is a Thursday, weekday 3.
    now = datetime(2026, 11, 12, 15, 0, tzinfo=TZ)
    weekday = now.isoweekday() - 1
    assert weekday == 3
    open_hours = ItemRule(None, None, time(10, 0), time(18, 0), (0, 1, 2, 3, 4))
    assert item_active(open_hours, now) is True
    weekend = ItemRule(None, None, None, None, (5, 6))
    assert item_active(weekend, now) is False
    assert parse_weekdays(None) == tuple(range(7))
    assert parse_weekdays([]) == tuple()


def test_power_mode_and_edges():
    assert power_should_play(False, time(10, 0), time(21, 0), time(23, 0)) is True
    assert power_should_play(True, None, time(21, 0), time(23, 0)) is True
    assert power_should_play(True, time(22, 0), time(6, 0), time(23, 0)) is True
    assert power_should_play(True, time(22, 0), time(6, 0), time(12, 0)) is False
    assert resolve_power_mode(override_mode="blackout", blackout_enabled=True, should_play=True) == (
        "blackout",
        "override",
    )
    assert resolve_power_mode(override_mode=None, blackout_enabled=True, should_play=False) == (
        "blackout",
        "schedule",
    )
    assert resolve_power_mode(override_mode=None, blackout_enabled=False, should_play=False) == (
        "play",
        "schedule_no_blackout",
    )

    now = datetime(2026, 11, 12, 21, 0, 30, tzinfo=TZ)
    found = plan_transitions(
        now,
        enabled=True,
        on_time=time(10, 0),
        off_time=time(21, 0),
        fired=set(),
        grace_seconds=120,
    )
    assert [item.kind for item in found] == ["off"]
    again = plan_transitions(
        now,
        enabled=True,
        on_time=time(10, 0),
        off_time=time(21, 0),
        fired={found[0].slot_key},
        grace_seconds=120,
    )
    assert again == []

    after_midnight = datetime(2026, 11, 13, 0, 0, 20, tzinfo=TZ)
    crossed = plan_transitions(
        after_midnight,
        enabled=True,
        on_time=time(10, 0),
        off_time=time(23, 59),
        fired=set(),
        grace_seconds=90,
    )
    assert any(item.kind == "off" and item.slot_key.startswith("2026-11-12") for item in crossed)

    hours_later = datetime(2026, 11, 12, 23, 30, tzinfo=TZ)
    missed = plan_transitions(
        hours_later,
        enabled=True,
        on_time=time(10, 0),
        off_time=time(21, 0),
        fired=set(),
        grace_seconds=120,
    )
    assert missed == []


def test_scheduler_wait_lands_on_the_minute():
    # A 30s poll must not sleep across HH:MM, or a 21:00 edge waits until 21:00:30.
    for second in range(60):
        now = datetime(2026, 11, 15, 21, 0, second, tzinfo=TZ)
        delay = scheduler_wait_seconds(now, 30)
        arrival = now + timedelta(seconds=delay)
        assert arrival <= datetime(2026, 11, 15, 21, 1, 0, 250000, tzinfo=TZ)
        assert delay <= 30.25
    almost = datetime(2026, 11, 15, 20, 59, 50, tzinfo=TZ)
    assert scheduler_wait_seconds(almost, 30) == pytest.approx(10.25)
    mid = datetime(2026, 11, 15, 21, 0, 40, tzinfo=TZ)
    assert scheduler_wait_seconds(mid, 30) == pytest.approx(20.25)
    started = datetime(2026, 11, 15, 20, 59, 50, tzinfo=TZ)
    finished = datetime(2026, 11, 15, 21, 0, 5, tzinfo=TZ)
    assert crossed_minute(started, finished) is True
    assert crossed_minute(finished, finished + timedelta(seconds=2)) is False
