from datetime import date, datetime

import pytest

from app.config import ROUTINE_HORIZON_DAYS, TIMEZONE, WINDOW_STARTS
from app.enums import Urgency
from app.scheduling import Window, candidate_windows, in_service_area


def at(y, m, d, h, minute=0):
    return datetime(y, m, d, h, minute, tzinfo=TIMEZONE)


TUESDAY_0930 = at(2026, 12, 8, 9, 30)
SATURDAY_1700 = at(2026, 12, 12, 17)


@pytest.mark.parametrize(
    ("zip_code", "served"),
    [("78704", True), ("78704-1234", True), ("78664", False), ("10001", False)],
)
def test_service_area(zip_code, served):
    assert in_service_area(zip_code) is served


def test_emergencies_get_no_windows():
    assert candidate_windows(Urgency.EMERGENCY, TUESDAY_0930) == []


def test_urgent_starts_with_todays_unstarted_windows():
    windows = candidate_windows(Urgency.URGENT, TUESDAY_0930)
    today = [w for w in windows if w.day == date(2026, 12, 8)]
    # 8am window already started at 9:30; 10am onward is still open
    assert [w.start_hour for w in today] == [10, 12, 14, 16]
    assert {w.day for w in windows} == {date(2026, 12, 8), date(2026, 12, 9)}


def test_urgent_on_saturday_evening_skips_sunday():
    days = {w.day for w in candidate_windows(Urgency.URGENT, SATURDAY_1700)}
    # Nothing left Saturday, closed Sunday: Monday and Tuesday
    assert days == {date(2026, 12, 14), date(2026, 12, 15)}


def test_routine_starts_tomorrow_and_skips_sundays():
    windows = candidate_windows(Urgency.ROUTINE, TUESDAY_0930)
    days = sorted({w.day for w in windows})
    assert days[0] == date(2026, 12, 9)
    assert (days[-1] - date(2026, 12, 8)).days <= ROUTINE_HORIZON_DAYS
    assert all(d.weekday() != 6 for d in days)
    assert len(windows) == len(days) * len(WINDOW_STARTS)


def test_window_label_reads_naturally():
    assert Window(date(2026, 12, 8), 10).label == "Tuesday December 8, between 10am and 12pm"
    assert Window(date(2026, 12, 8), 12).label == "Tuesday December 8, between 12pm and 2pm"


def test_utc_input_is_converted_to_local_time():
    # 15:30 UTC is 9:30 in Austin (CST, UTC-6)
    utc = datetime.fromisoformat("2026-12-08T15:30:00+00:00")
    assert candidate_windows(Urgency.URGENT, utc) == candidate_windows(Urgency.URGENT, TUESDAY_0930)
