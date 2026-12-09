"""Anomaly / rule-based detection on the event history.

Each rule is a class with the same `check(events)` method (abstract base
class `AnomalyRule`). Every threshold is a constructor parameter with a
documented default - there are no magic numbers inside the logic.

Rules and their known false positives
-------------------------------------
EnergySpikeRule(factor=3.0, min_history=5)
    Flags an hourly energy reading that is more than `factor` times the
    device's average of its previous readings. A long spike (e.g. a siren
    running for hours) is reported once, when it starts, not every hour.
    False positive: a lamp that was dimmed to 10% for days and is then set
    to 100% looks like a "spike" although it is normal use.

FrequentToggleRule(max_switches=6, window_minutes=60)
    Flags a device that is switched on/off more than `max_switches` times
    inside a sliding time window (faulty relay, a child playing, a hacked
    device).
    False positive: someone testing a new device, or an automation rule
    whose hysteresis is set too small.

TemperatureOutlierRule(max_deviation=8.0, min_readings=3)
    Flags a temperature reading that differs from the sensor's average of
    its previous readings by more than `max_deviation` °C (broken sensor,
    open window in winter, fire).
    False positive: a sensor placed next to an oven or in direct sunlight.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Sequence

from .events import Event, EventLog, EventType
from .exceptions import InvalidValueError


@dataclass(frozen=True)
class Anomaly:
    rule: str
    timestamp: datetime
    source_name: str
    room: str
    message: str

    def __str__(self) -> str:
        return f"{self.timestamp:%Y-%m-%d %H:%M} [{self.rule}] {self.room}/{self.source_name}: {self.message}"


class AnomalyRule(ABC):
    """Contract of a detection rule."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Short rule name."""

    @abstractmethod
    def check(self, events: Sequence[Event]) -> list[Anomaly]:
        """Return all anomalies found in the (time ordered) events."""


class EnergySpikeRule(AnomalyRule):
    def __init__(self, factor: float = 3.0, min_history: int = 5) -> None:
        if factor <= 1:
            raise InvalidValueError("Spike factor must be greater than 1.")
        if min_history < 1:
            raise InvalidValueError("min_history must be at least 1.")
        self._factor = Decimal(str(factor))
        self._min_history = min_history

    @property
    def name(self) -> str:
        return "EnergySpike"

    def check(self, events: Sequence[Event]) -> list[Anomaly]:
        history: dict[str, list[Decimal]] = defaultdict(list)
        in_spike: set[str] = set()      # devices whose spike was already reported
        found = []
        for event in events:
            if event.event_type is not EventType.ENERGY_USED or event.value is None:
                continue
            previous = history[event.source_id]
            if len(previous) >= self._min_history:
                average = sum(previous) / len(previous)
                if event.value <= average * self._factor:
                    in_spike.discard(event.source_id)
                elif event.source_id not in in_spike:
                    in_spike.add(event.source_id)
                    found.append(Anomaly(self.name, event.timestamp, event.source_name, event.room,
                                         f"{event.value.normalize():f} kWh is more than {self._factor}x "
                                         f"the average {average:.3f} kWh"))
            previous.append(event.value)
        return found


class FrequentToggleRule(AnomalyRule):
    def __init__(self, max_switches: int = 6, window_minutes: int = 60) -> None:
        if max_switches < 1 or window_minutes < 1:
            raise InvalidValueError("max_switches and window_minutes must be positive.")
        self._max = max_switches
        self._window = timedelta(minutes=window_minutes)

    @property
    def name(self) -> str:
        return "FrequentToggle"

    def check(self, events: Sequence[Event]) -> list[Anomaly]:
        windows: dict[str, deque] = defaultdict(deque)
        already_reported: set[tuple[str, datetime]] = set()
        found = []
        for event in events:
            if event.event_type not in (EventType.POWER_ON, EventType.POWER_OFF):
                continue
            window = windows[event.source_id]
            window.append(event.timestamp)
            while window and event.timestamp - window[0] > self._window:
                window.popleft()      # sliding window: drop switches that are too old
            key = (event.source_id, window[0])
            if len(window) > self._max and key not in already_reported:
                already_reported.add(key)
                found.append(Anomaly(self.name, event.timestamp, event.source_name, event.room,
                                     f"switched {len(window)} times within "
                                     f"{int(self._window.total_seconds() // 60)} minutes"))
        return found


class TemperatureOutlierRule(AnomalyRule):
    def __init__(self, max_deviation: float = 8.0, min_readings: int = 3) -> None:
        if max_deviation <= 0 or min_readings < 1:
            raise InvalidValueError("max_deviation and min_readings must be positive.")
        self._max_deviation = Decimal(str(max_deviation))
        self._min_readings = min_readings

    @property
    def name(self) -> str:
        return "TemperatureOutlier"

    def check(self, events: Sequence[Event]) -> list[Anomaly]:
        history: dict[str, list[Decimal]] = defaultdict(list)
        found = []
        for event in events:
            if (event.event_type is not EventType.SENSOR_READING
                    or event.source_kind != "TemperatureSensor" or event.value is None):
                continue
            previous = history[event.source_id]
            if len(previous) >= self._min_readings:
                average = sum(previous) / len(previous)
                if abs(event.value - average) > self._max_deviation:
                    found.append(Anomaly(self.name, event.timestamp, event.source_name, event.room,
                                         f"{event.value.normalize():f}°C differs more than "
                                         f"{self._max_deviation}°C from the average {average:.1f}°C"))
            previous.append(event.value)
        return found


class AnomalyDetector:
    """Runs a list of rules over the history (each rule via the same `check` call)."""

    def __init__(self, rules: Sequence[AnomalyRule] | None = None) -> None:
        self._rules = list(rules) if rules is not None else self.default_rules()

    @staticmethod
    def default_rules() -> list[AnomalyRule]:
        return [EnergySpikeRule(), FrequentToggleRule(), TemperatureOutlierRule()]

    @property
    def rules(self) -> tuple:
        return tuple(self._rules)

    def detect(self, event_log: EventLog) -> list[Anomaly]:
        events = event_log.events
        found = []
        for rule in self._rules:
            found.extend(rule.check(events))
        return sorted(found, key=lambda anomaly: anomaly.timestamp)
