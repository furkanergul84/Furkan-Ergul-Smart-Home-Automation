"""Analytics output computed from the stored event history."""

from __future__ import annotations

from collections import Counter, defaultdict

from .events import EventLog, EventType
from .values import Energy

# Events caused by people or rules (not the hourly energy bookkeeping).
ACTIVITY_TYPES = (EventType.POWER_ON, EventType.POWER_OFF, EventType.SETTING_CHANGED, EventType.ALARM)


class Analytics:
    def __init__(self, event_log: EventLog) -> None:
        self._log = event_log

    def top_devices_by_energy(self, n: int = 3) -> list[tuple[str, Energy]]:
        """The `n` devices that used the most energy."""
        totals: dict[str, Energy] = defaultdict(Energy.zero)
        for event in self._log.search(event_types=[EventType.ENERGY_USED]):
            totals[event.source_name] = totals[event.source_name] + event.energy
        return sorted(totals.items(), key=lambda item: item[1], reverse=True)[:n]

    def peak_consumption_hour(self) -> tuple[int, Energy] | None:
        """Hour of the day (0-23) with the highest total energy use."""
        per_hour: dict[int, Energy] = defaultdict(Energy.zero)
        for event in self._log.search(event_types=[EventType.ENERGY_USED]):
            per_hour[event.timestamp.hour] = per_hour[event.timestamp.hour] + event.energy
        if not per_hour:
            return None
        return max(per_hour.items(), key=lambda item: item[1])

    def busiest_hour(self) -> tuple[int, int] | None:
        """Hour of the day with the most user/automation activity (switches, settings, alarms)."""
        counts = Counter(e.timestamp.hour for e in self._log.search(event_types=ACTIVITY_TYPES))
        return counts.most_common(1)[0] if counts else None

    def most_active_room(self) -> tuple[str, int] | None:
        counts = Counter(e.room for e in self._log.search(event_types=ACTIVITY_TYPES))
        return counts.most_common(1)[0] if counts else None

    def summary(self) -> dict:
        return {
            "top_devices": self.top_devices_by_energy(3),
            "peak_hour": self.peak_consumption_hour(),
            "busiest_hour": self.busiest_hour(),
            "most_active_room": self.most_active_room(),
        }
