"""Operation history: every state change of the house becomes an `Event`.

History is first-class data. Running totals, monthly reports, search,
analytics and anomaly detection are all computed by iterating over the
`EventLog`, never from a cached counter.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Iterable

from .clock import SystemClock
from .exceptions import InvalidValueError, PersistenceError
from .values import Energy, to_decimal


class EventType(Enum):
    POWER_ON = "power_on"
    POWER_OFF = "power_off"
    SETTING_CHANGED = "setting_changed"
    ENERGY_USED = "energy_used"
    SENSOR_READING = "sensor_reading"
    ALARM = "alarm"

    @classmethod
    def parse(cls, text: str) -> EventType:
        try:
            return cls(text.strip().lower())
        except (ValueError, AttributeError):
            raise InvalidValueError(f"Unknown event type: {text!r}.") from None


@dataclass(frozen=True)
class Event:
    """One immutable record of the history: when, what, which object, how much, result."""

    event_id: int
    timestamp: datetime
    event_type: EventType
    source_id: str          # DEV-001 / SEN-002
    source_name: str        # "Ceiling Light"
    source_kind: str        # "Light", "Thermostat", "TemperatureSensor" ...
    room: str
    value: Decimal | None = None
    unit: str = ""
    resulting_state: str = ""
    description: str = ""

    @property
    def energy(self) -> Energy:
        """Energy of an ENERGY_USED event (zero for any other type)."""
        if self.event_type is EventType.ENERGY_USED and self.value is not None:
            return Energy(self.value)
        return Energy.zero()

    # ---- persistence: dates and decimals are stored as strings ----------
    def to_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp.isoformat(),
            "event_type": self.event_type.value,
            "source_id": self.source_id,
            "source_name": self.source_name,
            "source_kind": self.source_kind,
            "room": self.room,
            "value": None if self.value is None else str(self.value),
            "unit": self.unit,
            "resulting_state": self.resulting_state,
            "description": self.description,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Event:
        try:
            return cls(
                event_id=int(data["event_id"]),
                timestamp=datetime.fromisoformat(data["timestamp"]),
                event_type=EventType(data["event_type"]),
                source_id=str(data["source_id"]),
                source_name=str(data["source_name"]),
                source_kind=str(data["source_kind"]),
                room=str(data.get("room", "")),
                value=None if data.get("value") is None else to_decimal(data["value"]),
                unit=str(data.get("unit", "")),
                resulting_state=str(data.get("resulting_state", "")),
                description=str(data.get("description", "")),
            )
        except (KeyError, ValueError, TypeError) as error:
            raise PersistenceError(f"Invalid event record: {error}") from error

    def __str__(self) -> str:
        value = "" if self.value is None else f" {self.value.normalize():f}{self.unit}"
        return (f"{self.timestamp:%Y-%m-%d %H:%M} #{self.event_id:<4} "
                f"{self.event_type.value:<15} {self.room:<12} {self.source_name:<20}"
                f"{value} -> {self.resulting_state}")


class EventLog:
    """Append-only list of events with search, running total and summaries."""

    def __init__(self, clock=None) -> None:
        self._clock = clock or SystemClock()
        self._events: list[Event] = []

    @property
    def clock(self):
        return self._clock

    # ---- writing -----------------------------------------------------------
    def record(self, event_type: EventType, source_id: str, source_name: str,
               source_kind: str, room: str = "", value=None, unit: str = "",
               resulting_state: str = "", description: str = "") -> Event:
        if not isinstance(event_type, EventType):
            raise InvalidValueError("event_type must be an EventType.")
        event = Event(
            event_id=len(self._events) + 1,
            timestamp=self._clock.now(),
            event_type=event_type,
            source_id=source_id,
            source_name=source_name,
            source_kind=source_kind,
            room=room,
            value=None if value is None else to_decimal(value),
            unit=unit,
            resulting_state=resulting_state,
            description=description,
        )
        self._events.append(event)
        return event

    # ---- reading (read-only copies) ---------------------------------------
    @property
    def events(self) -> tuple[Event, ...]:
        return tuple(self._events)

    def __len__(self) -> int:
        return len(self._events)

    def __iter__(self):
        return iter(tuple(self._events))

    # ---- search & filter algorithm ----------------------------------------
    def search(self, *, start: datetime | None = None, end: datetime | None = None,
               event_types: Iterable[EventType] | None = None,
               rooms: Iterable[str] | None = None,
               source_kinds: Iterable[str] | None = None,
               text: str | None = None,
               min_value=None, max_value=None) -> list[Event]:
        """Filter the history on any combination of dimensions.

        * date range:       start <= timestamp <= end
        * type / category:  event_types, rooms, source_kinds (case-insensitive)
        * numeric range:    min_value <= value <= max_value
        * free text:        substring of the device / sensor name (case-insensitive)

        Returns an empty list when nothing matches. Invalid ranges raise
        InvalidValueError instead of silently returning wrong results.
        """
        if start and end and start > end:
            raise InvalidValueError("Start date must be before end date.")
        low = None if min_value in (None, "") else to_decimal(min_value, "Minimum")
        high = None if max_value in (None, "") else to_decimal(max_value, "Maximum")
        if low is not None and high is not None and low > high:
            raise InvalidValueError("Minimum value must not be greater than maximum value.")

        types = set(event_types) if event_types else None
        room_set = {r.strip().lower() for r in rooms} if rooms else None
        kind_set = {k.strip().lower() for k in source_kinds} if source_kinds else None
        needle = text.strip().lower() if text and text.strip() else None

        result = []
        for event in self._events:          # simple linear scan, O(n)
            if start and event.timestamp < start:
                continue
            if end and event.timestamp > end:
                continue
            if types and event.event_type not in types:
                continue
            if room_set and event.room.lower() not in room_set:
                continue
            if kind_set and event.source_kind.lower() not in kind_set:
                continue
            if needle and needle not in event.source_name.lower():
                continue
            if low is not None or high is not None:
                if event.value is None:
                    continue
                if low is not None and event.value < low:
                    continue
                if high is not None and event.value > high:
                    continue
            result.append(event)
        return result

    # ---- iterative calculations ------------------------------------------
    def total_energy(self, **filters) -> Energy:
        """Sum of all ENERGY_USED events (optionally filtered), by iterating the history."""
        filters["event_types"] = [EventType.ENERGY_USED]
        total = Energy.zero()
        for event in self.search(**filters):
            total = total + event.energy
        return total

    def running_energy(self) -> list[tuple[datetime, Energy]]:
        """Cumulative energy after each ENERGY_USED event (a running balance)."""
        running = Energy.zero()
        points = []
        for event in self._events:
            if event.event_type is EventType.ENERGY_USED:
                running = running + event.energy
                points.append((event.timestamp, running))
        return points

    # ---- persistence ------------------------------------------------------
    def to_list(self) -> list[dict]:
        return [event.to_dict() for event in self._events]

    def load_list(self, items: list[dict]) -> None:
        """Replace the history with saved events (used when loading from JSON)."""
        if not isinstance(items, list):
            raise PersistenceError("Event history must be a list.")
        events = [Event.from_dict(item) for item in items]
        events.sort(key=lambda e: e.event_id)
        self._events = events
