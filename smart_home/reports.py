"""Reports computed from the event history (never from cached counters)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from .events import EventLog, EventType
from .values import Energy


@dataclass(frozen=True)
class PeriodSummary:
    """Totals of one period (e.g. one month)."""

    period: str                         # "2026-12"
    energy: Energy
    event_count: int
    alarm_count: int
    energy_by_room: dict = field(default_factory=dict)
    energy_by_kind: dict = field(default_factory=dict)


class ReportGenerator:
    """Builds summaries by iterating over the EventLog."""

    def __init__(self, event_log: EventLog) -> None:
        self._log = event_log

    def period_summary(self, period_format: str = "%Y-%m") -> list[PeriodSummary]:
        """Group the history by period (default: month) and total every group."""
        groups: dict[str, list] = defaultdict(list)
        for event in self._log:
            groups[event.timestamp.strftime(period_format)].append(event)

        summaries = []
        for period in sorted(groups):
            events = groups[period]
            total = Energy.zero()
            by_room: dict[str, Energy] = defaultdict(Energy.zero)
            by_kind: dict[str, Energy] = defaultdict(Energy.zero)
            alarms = 0
            for event in events:
                if event.event_type is EventType.ENERGY_USED:
                    total = total + event.energy
                    by_room[event.room] = by_room[event.room] + event.energy
                    by_kind[event.source_kind] = by_kind[event.source_kind] + event.energy
                elif event.event_type is EventType.ALARM:
                    alarms += 1
            summaries.append(PeriodSummary(period, total, len(events), alarms,
                                           dict(by_room), dict(by_kind)))
        return summaries

    def monthly_summary(self) -> list[PeriodSummary]:
        return self.period_summary("%Y-%m")

    def daily_summary(self) -> list[PeriodSummary]:
        return self.period_summary("%Y-%m-%d")

    def energy_by_room(self) -> dict[str, Energy]:
        totals: dict[str, Energy] = defaultdict(Energy.zero)
        for event in self._log.search(event_types=[EventType.ENERGY_USED]):
            totals[event.room] = totals[event.room] + event.energy
        return dict(sorted(totals.items(), key=lambda item: item[1], reverse=True))

    def energy_by_device(self) -> dict[str, Energy]:
        """Total energy per device name, highest first."""
        totals: dict[str, Energy] = defaultdict(Energy.zero)
        for event in self._log.search(event_types=[EventType.ENERGY_USED]):
            totals[event.source_name] = totals[event.source_name] + event.energy
        return dict(sorted(totals.items(), key=lambda item: item[1], reverse=True))

    def format_monthly(self) -> str:
        lines = []
        for s in self.monthly_summary():
            lines.append(f"{s.period}: {s.energy} in {s.event_count} events, {s.alarm_count} alarms")
            for room, energy in sorted(s.energy_by_room.items(), key=lambda i: i[1], reverse=True):
                lines.append(f"    {room:<14} {energy}")
        return "\n".join(lines) if lines else "No history yet."
