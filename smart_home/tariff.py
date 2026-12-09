"""External reference data: the electricity tariff.

The tariff (price per kWh in tiers, VAT rate, source and date) is read
from a JSON file (`data/tariff.json`). Live scraping is NOT used. If the
file is missing or corrupt, a built-in fallback tariff is used and a
warning is returned, so the application never crashes because of bad
reference data.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from .exceptions import InvalidValueError
from .values import Money, to_decimal

DEFAULT_TARIFF_PATH = Path(__file__).resolve().parent.parent / "data" / "tariff.json"


@dataclass(frozen=True)
class TariffTier:
    """Price of one consumption band. `limit_kwh=None` means "no upper limit"."""

    limit_kwh: Decimal | None
    price_per_kwh: Money


class Tariff:
    """A tiered electricity tariff (immutable after creation)."""

    def __init__(self, tiers: list[TariffTier], vat_rate, source: str,
                 valid_from: str, is_fallback: bool = False) -> None:
        if not tiers:
            raise InvalidValueError("A tariff needs at least one tier.")
        currency = tiers[0].price_per_kwh.currency
        previous = Decimal(0)
        for i, tier in enumerate(tiers):
            if tier.price_per_kwh.amount < 0:
                raise InvalidValueError("Tariff prices cannot be negative.")
            if tier.price_per_kwh.currency != currency:
                raise InvalidValueError("All tiers must use the same currency.")
            last = i == len(tiers) - 1
            if tier.limit_kwh is None and not last:
                raise InvalidValueError("Only the last tier can be unlimited.")
            if tier.limit_kwh is not None:
                if tier.limit_kwh <= previous:
                    raise InvalidValueError("Tier limits must be increasing.")
                previous = tier.limit_kwh
        if tiers[-1].limit_kwh is not None:
            raise InvalidValueError("The last tier must have no upper limit.")
        vat = to_decimal(vat_rate, "VAT rate")
        if not Decimal(0) <= vat <= Decimal(1):
            raise InvalidValueError("VAT rate must be between 0 and 1.")

        self._tiers = tuple(tiers)
        self._vat_rate = vat
        self._currency = currency
        self._source = source
        self._valid_from = valid_from
        self._is_fallback = is_fallback

    tiers = property(lambda self: self._tiers)
    vat_rate = property(lambda self: self._vat_rate)
    currency = property(lambda self: self._currency)
    source = property(lambda self: self._source)
    valid_from = property(lambda self: self._valid_from)
    is_fallback = property(lambda self: self._is_fallback)

    # ---- alternative constructors ---------------------------------------
    @classmethod
    def from_dict(cls, data: dict) -> Tariff:
        try:
            currency = data.get("currency", "TRY")
            tiers = [
                TariffTier(
                    None if t.get("up_to_kwh") is None else to_decimal(t["up_to_kwh"], "Tier limit"),
                    Money(t["price_per_kwh"], currency),
                )
                for t in data["tiers"]
            ]
            return cls(tiers, data.get("vat_rate", "0"), str(data.get("source", "unknown")),
                       str(data.get("valid_from", "unknown")))
        except (KeyError, TypeError, AttributeError) as error:
            raise InvalidValueError(f"Tariff data is incomplete: {error}") from error

    @classmethod
    def fallback(cls) -> Tariff:
        """Built-in values used when the reference file cannot be used."""
        return cls(
            [TariffTier(Decimal(150), Money("2.00")), TariffTier(None, Money("3.00"))],
            "0.20", "built-in fallback (no reference file)", "n/a", is_fallback=True,
        )

    def __str__(self) -> str:
        bands = ", ".join(
            f"{'rest' if t.limit_kwh is None else f'<= {t.limit_kwh} kWh'}: "
            f"{t.price_per_kwh.amount} {t.price_per_kwh.currency}/kWh"
            for t in self._tiers)
        return f"Tariff [{bands}] + VAT {self._vat_rate * 100:.0f}% (source: {self._source}, {self._valid_from})"


def load_tariff(path: str | Path = DEFAULT_TARIFF_PATH) -> tuple[Tariff, str | None]:
    """Load the tariff safely. Returns (tariff, warning). Never raises."""
    path = Path(path)
    try:
        with path.open(encoding="utf-8") as file:
            return Tariff.from_dict(json.load(file)), None
    except FileNotFoundError:
        warning = f"Tariff file not found ({path.name}); using fallback tariff."
    except (json.JSONDecodeError, UnicodeDecodeError):
        warning = f"Tariff file {path.name} is not valid JSON; using fallback tariff."
    except InvalidValueError as error:
        warning = f"Tariff file {path.name} is invalid ({error}); using fallback tariff."
    return Tariff.fallback(), warning
