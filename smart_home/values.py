"""Immutable value objects.

Instead of passing raw floats around ("primitive obsession"), the system
uses small immutable types that know their unit:

* `Energy` - an amount of electrical energy in kWh
* `Money`  - an amount of money in a currency (TRY by default)

Both are frozen dataclasses: once created they can never change. Every
arithmetic operator returns a NEW object and leaves the operands untouched.
`Decimal` is used instead of `float` so that 0.1 + 0.2 is exactly 0.3.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .exceptions import IncompatibleUnitError, InvalidValueError

CENT = Decimal("0.01")
MILLI = Decimal("0.001")


def to_decimal(value, what: str = "value") -> Decimal:
    """Convert int / float / str / Decimal to Decimal, rejecting bad input early."""
    if value is None or isinstance(value, bool):
        raise InvalidValueError(f"{what} must be a number, got {value!r}.")
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    elif isinstance(value, float):
        result = Decimal(str(value))  # str() avoids binary float noise
    elif isinstance(value, str):
        try:
            result = Decimal(value.strip())
        except InvalidOperation:
            raise InvalidValueError(f"{what} must be a number, got {value!r}.") from None
    else:
        raise InvalidValueError(f"{what} must be a number, got {type(value).__name__}.")
    if not result.is_finite():
        raise InvalidValueError(f"{what} must be a finite number.")
    return result


@dataclass(frozen=True, order=True)
class Energy:
    """An amount of electrical energy in kilowatt-hours (kWh). Never negative."""

    kwh: Decimal

    def __post_init__(self) -> None:
        value = to_decimal(self.kwh, "Energy")
        if value < 0:
            raise InvalidValueError("Energy cannot be negative.")
        # frozen dataclass: the only way to normalise the field is object.__setattr__
        object.__setattr__(self, "kwh", value)

    # ---- alternative constructors ---------------------------------------
    @classmethod
    def zero(cls) -> Energy:
        return cls(Decimal(0))

    @classmethod
    def from_power(cls, watts, hours) -> Energy:
        """Energy (kWh) = power (W) x time (h) / 1000."""
        w = to_decimal(watts, "Power")
        h = to_decimal(hours, "Duration")
        if w < 0 or h < 0:
            raise InvalidValueError("Power and duration cannot be negative.")
        return cls(w * h / Decimal(1000))

    # ---- operators: always return a NEW object --------------------------
    def _check(self, other) -> Energy:
        if not isinstance(other, Energy):
            raise IncompatibleUnitError(
                f"Cannot combine Energy with {type(other).__name__}.")
        return other

    def __add__(self, other: Energy) -> Energy:
        return Energy(self.kwh + self._check(other).kwh)

    def __sub__(self, other: Energy) -> Energy:
        result = self.kwh - self._check(other).kwh
        if result < 0:
            raise InvalidValueError("Energy subtraction would give a negative amount.")
        return Energy(result)

    def __mul__(self, factor) -> Energy:
        if isinstance(factor, (Energy, Money)):
            raise IncompatibleUnitError("Energy can only be multiplied by a plain number.")
        return Energy(self.kwh * to_decimal(factor, "Factor"))

    __rmul__ = __mul__

    def __bool__(self) -> bool:
        return self.kwh != 0

    def rounded(self) -> Energy:
        return Energy(self.kwh.quantize(MILLI, rounding=ROUND_HALF_UP))

    def __str__(self) -> str:
        return f"{self.kwh.quantize(MILLI, rounding=ROUND_HALF_UP)} kWh"


@dataclass(frozen=True)
class Money:
    """An amount of money in a given ISO currency (default TRY)."""

    amount: Decimal
    currency: str = "TRY"

    def __post_init__(self) -> None:
        object.__setattr__(self, "amount", to_decimal(self.amount, "Amount"))
        if not (isinstance(self.currency, str) and len(self.currency) == 3
                and self.currency.isalpha()):
            raise InvalidValueError("Currency must be a 3-letter code such as 'TRY'.")
        object.__setattr__(self, "currency", self.currency.upper())

    @classmethod
    def zero(cls, currency: str = "TRY") -> Money:
        return cls(Decimal(0), currency)

    def _check(self, other) -> Money:
        if not isinstance(other, Money):
            raise IncompatibleUnitError(f"Cannot combine Money with {type(other).__name__}.")
        if other.currency != self.currency:
            raise IncompatibleUnitError(
                f"Cannot combine {self.currency} with {other.currency}.")
        return other

    def __add__(self, other: Money) -> Money:
        return Money(self.amount + self._check(other).amount, self.currency)

    def __sub__(self, other: Money) -> Money:
        return Money(self.amount - self._check(other).amount, self.currency)

    def __mul__(self, factor) -> Money:
        if isinstance(factor, (Energy, Money)):
            raise IncompatibleUnitError("Money can only be multiplied by a plain number.")
        return Money(self.amount * to_decimal(factor, "Factor"), self.currency)

    __rmul__ = __mul__

    def __lt__(self, other: Money) -> bool:
        return self.amount < self._check(other).amount

    def __le__(self, other: Money) -> bool:
        return self.amount <= self._check(other).amount

    def rounded(self) -> Money:
        """Round to cents using commercial rounding (0.005 -> 0.01)."""
        return Money(self.amount.quantize(CENT, rounding=ROUND_HALF_UP), self.currency)

    def __str__(self) -> str:
        return f"{self.amount.quantize(CENT, rounding=ROUND_HALF_UP)} {self.currency}"
