"""Automation rules: the house reacts to sensor readings by itself.

Every rule implements the same `apply(house)` method (abstract base class
`AutomationRule`); the controller runs a list of rules without knowing
their concrete types. New rules can be added without changing the
controller (open/closed principle).
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from .devices import Thermostat
from .exceptions import InvalidValueError
from .sensors import TemperatureSensor


class AutomationRule(ABC):
    """Contract of an automation rule."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Short name shown in logs and the web UI."""

    @abstractmethod
    def apply(self, house) -> list[str]:
        """Check the house and act. Returns human readable descriptions of actions."""

    def __str__(self) -> str:
        return self.name


class HeatingRule(AutomationRule):
    """If the room temperature < threshold, the heater (thermostat) turns on.

    A hysteresis band avoids switching on and off every hour:
    ON  when temperature <  threshold
    OFF when temperature >= threshold + hysteresis
    """

    def __init__(self, threshold: float = 19.0, hysteresis: float = 1.0) -> None:
        if not -10 <= threshold <= 35:
            raise InvalidValueError("Threshold must be between -10 and 35 °C.")
        if hysteresis < 0:
            raise InvalidValueError("Hysteresis cannot be negative.")
        self._threshold = float(threshold)
        self._hysteresis = float(hysteresis)

    @property
    def name(self) -> str:
        return f"Heating < {self._threshold:.1f}°C"

    def apply(self, house) -> list[str]:
        actions = []
        for room in house:
            readings = [s.value for s in room.sensors_of_type(TemperatureSensor)
                        if s.value is not None]
            thermostats = room.devices_of_type(Thermostat)
            if not readings or not thermostats:
                continue
            average = sum(readings) / len(readings)
            for thermostat in thermostats:
                thermostat.update_current_temperature(average)
                if average < self._threshold and not thermostat.is_on:
                    thermostat.turn_on()
                    actions.append(f"{room.name}: {average:.1f}°C < {self._threshold}°C "
                                   f"-> {thermostat.name} ON")
                elif average >= self._threshold + self._hysteresis and thermostat.is_on:
                    thermostat.turn_off()
                    actions.append(f"{room.name}: {average:.1f}°C warm enough "
                                   f"-> {thermostat.name} OFF")
        return actions
