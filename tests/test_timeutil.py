from datetime import datetime, timezone

from scripts.oslib.timeutil import in_poll_window, london


def test_bst_summer_window():
    # 05:30 UTC in July is 06:30 London: outside the window
    assert not in_poll_window(datetime(2027, 7, 1, 5, 30, tzinfo=timezone.utc))
    # 06:30 UTC in July is 07:30 London: inside
    assert in_poll_window(datetime(2027, 7, 1, 6, 30, tzinfo=timezone.utc))


def test_gmt_winter_window():
    assert in_poll_window(datetime(2026, 12, 1, 7, 0, tzinfo=timezone.utc))
    assert not in_poll_window(datetime(2026, 12, 1, 23, 30, tzinfo=timezone.utc))


def test_london_offset():
    assert london(datetime(2027, 7, 1, 12, 0, tzinfo=timezone.utc)).hour == 13
