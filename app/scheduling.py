"""Service area and arrival-window rules. Pure functions: no database, no clock.

Which windows a job may be offered depends on its urgency:
- emergency: none. The job is dispatched immediately instead of booked.
- urgent:    the next two working days, starting today (windows not yet started).
- routine:   working days from tomorrow up to ROUTINE_HORIZON_DAYS out.
Capacity (how many jobs a window already holds) is checked in app.services.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app import config
from app.enums import Urgency


def in_service_area(zip_code: str) -> bool:
    """Accepts ZIP or ZIP+4."""
    return zip_code[:5] in config.SERVICE_ZIPS


@dataclass(frozen=True, order=True)
class Window:
    day: date
    start_hour: int

    @property
    def end_hour(self) -> int:
        return self.start_hour + config.WINDOW_HOURS

    @property
    def label(self) -> str:
        """Spoken form, e.g. 'Tuesday December 8, between 10am and 12pm'."""
        return (
            f"{self.day:%A %B} {self.day.day}, between "
            f"{_hour(self.start_hour)} and {_hour(self.end_hour)}"
        )


def _hour(h: int) -> str:
    suffix = "am" if h < 12 else "pm"
    return f"{(h - 1) % 12 + 1}{suffix}"


def is_valid_start(hour: int) -> bool:
    return hour in config.WINDOW_STARTS


def candidate_windows(urgency: Urgency, now: datetime) -> list[Window]:
    """Every window a job of this urgency may be offered, ignoring capacity."""
    if urgency is Urgency.EMERGENCY:
        return []

    local = now.astimezone(config.TIMEZONE)
    today = local.date()

    def open_windows(day: date) -> list[Window]:
        if day.weekday() not in config.WORKDAYS:
            return []
        return [
            Window(day, start)
            for start in config.WINDOW_STARTS
            if not (day == today and start <= local.hour)  # already started or past
        ]

    if urgency is Urgency.URGENT:
        # The next N working days that still have windows left, starting today. A
        # Saturday-evening call gets Monday and Tuesday, not just Monday.
        windows: list[Window] = []
        days_found, day = 0, today
        while days_found < 1 + config.URGENT_HORIZON_DAYS:
            if found := open_windows(day):
                windows += found
                days_found += 1
            day += timedelta(days=1)
        return windows

    return [
        w
        for n in range(1, config.ROUTINE_HORIZON_DAYS + 1)
        for w in open_windows(today + timedelta(days=n))
    ]
