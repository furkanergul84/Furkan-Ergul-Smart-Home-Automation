"""Clocks: where the system gets "now" from.

The house never calls `datetime.now()` directly; it asks a clock object.
`SystemClock` gives the real time, `SimulatedClock` lets the simulation
(and the unit tests) move time forward hour by hour. Both have the same
`now()` method, so they are interchangeable (duck typing / polymorphism).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from .exceptions import InvalidValueError


class SystemClock:
    """Real wall-clock time (seconds dropped for readable logs)."""

    def now(self) -> datetime:
        return datetime.now().replace(microsecond=0)


class SimulatedClock:
    """A clock that only moves when `advance()` is called."""

    def __init__(self, start: datetime | None = None) -> None:
        self._now = (start or datetime.now()).replace(microsecond=0)

    def now(self) -> datetime:
        return self._now

    def advance(self, hours: float = 0, minutes: float = 0) -> None:
        if hours < 0 or minutes < 0:
            raise InvalidValueError("A clock cannot go backwards.")
        self._now += timedelta(hours=hours, minutes=minutes)

    def set(self, moment: datetime) -> None:
        if moment < self._now:
            raise InvalidValueError("A clock cannot go backwards.")
        self._now = moment.replace(microsecond=0)
