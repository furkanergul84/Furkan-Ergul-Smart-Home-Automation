"""Domain computation: the tiered monthly electricity bill.

Formula (rate period = one calendar month, tier limits reset every month)
-----------------------------------------------------------------------
For the tiers 1..n with upper limits L1 < L2 < ... (last tier unlimited)
and prices P1..Pn (TRY per kWh), and the month's consumption E (kWh):

    band_i   = L_i - L_(i-1)            (L_0 = 0, last band = infinite)
    e_i      = min(remaining energy, band_i)
    line_i   = round(e_i x P_i, 2)
    subtotal = line_1 + ... + line_n
    VAT      = round(subtotal x vat_rate, 2)
    total    = subtotal + VAT

Rounding: every money amount is rounded to 0.01 TRY with ROUND_HALF_UP
(0.005 -> 0.01) at the moment it is printed on the bill, so the printed
lines always add up exactly to the printed total.

Example (tariff 2.0767 / 3.1150 TRY, limit 150 kWh, VAT 20%), E = 200 kWh:
    150 x 2.0767 = 311.505 -> 311.51
     50 x 3.1150 = 155.75
    subtotal 467.26, VAT 93.45, total 560.71 TRY
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .events import EventLog
from .reports import ReportGenerator
from .tariff import Tariff
from .values import Energy, Money


@dataclass(frozen=True)
class BillLine:
    band: str
    energy: Energy
    unit_price: Money
    amount: Money


@dataclass(frozen=True)
class Bill:
    period: str
    energy: Energy
    lines: tuple
    subtotal: Money
    vat: Money
    total: Money
    tariff_source: str

    def __str__(self) -> str:
        rows = [f"Bill {self.period}: {self.energy}"]
        for line in self.lines:
            rows.append(f"   {line.band:<16} {line.energy} x {line.unit_price.amount} = {line.amount}")
        rows.append(f"   subtotal {self.subtotal} + VAT {self.vat} = TOTAL {self.total}")
        return "\n".join(rows)


class BillCalculator:
    """Calculates bills with a given Tariff (the tariff is injected)."""

    def __init__(self, tariff: Tariff) -> None:
        self._tariff = tariff

    @property
    def tariff(self) -> Tariff:
        return self._tariff

    def calculate(self, energy: Energy, period: str = "") -> Bill:
        remaining = energy.kwh
        lower = Decimal(0)
        lines = []
        subtotal = Money.zero(self._tariff.currency)
        for tier in self._tariff.tiers:
            if tier.limit_kwh is None:
                used = remaining
                band = f"> {lower} kWh"
            else:
                used = min(remaining, tier.limit_kwh - lower)
                band = f"{lower}-{tier.limit_kwh} kWh"
            if used > 0:
                amount = (tier.price_per_kwh * used).rounded()
                lines.append(BillLine(band, Energy(used), tier.price_per_kwh, amount))
                subtotal = subtotal + amount
            remaining -= used
            if tier.limit_kwh is not None:
                lower = tier.limit_kwh
            if remaining <= 0:
                break
        vat = (subtotal * self._tariff.vat_rate).rounded()
        return Bill(period, energy, tuple(lines), subtotal, vat, subtotal + vat,
                    self._tariff.source)

    def monthly_bills(self, event_log: EventLog) -> list[Bill]:
        """One bill per calendar month found in the history."""
        return [self.calculate(summary.energy, summary.period)
                for summary in ReportGenerator(event_log).monthly_summary()]
