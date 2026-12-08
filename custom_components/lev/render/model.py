"""What the screens are drawn from. Plain data, no Home Assistant objects."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass
class WeatherNow:
    """Current conditions."""

    condition: str
    temperature: float | None = None
    humidity: float | None = None


@dataclass
class ForecastDay:
    """One day of the daily forecast."""

    day: date
    condition: str
    high: float | None = None
    low: float | None = None
    precipitation: float | None = None


@dataclass
class Tile:
    """One item of the home block: an icon, a label and a value."""

    icon: str
    label: str
    value: str
    unit: str | None = None
    wide: bool = False  # takes a whole row (lists of names, long values)


@dataclass
class Event:
    """One calendar event."""

    start: datetime | date
    summary: str
    calendar: str

    @property
    def all_day(self) -> bool:
        """True for events that have a date but no time."""
        return not isinstance(self.start, datetime)


@dataclass
class TodayData:
    """Everything the "today" screen shows."""

    now: datetime  # local, timezone-aware
    lang: str = "en"
    weather: WeatherNow | None = None
    forecast: list[ForecastDay] = field(default_factory=list)
    precipitation_unit: str = "mm"
    tiles: list[Tile] = field(default_factory=list)
    events: list[Event] | None = None  # None: no calendar configured, hide the block
    battery: int | None = None
