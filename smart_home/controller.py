"""The controller is the "brain" (facade) that the user / web layer talks to.

It does not store devices itself; it works on a House that is given to it
from outside (dependency injection). It only depends on the abstract
`Device`, `Sensor` and `AutomationRule` contracts, so new device types and
rules can be added later without changing this class.
"""

from __future__ import annotations

from .devices import Device, Thermostat
from .exceptions import DeviceNotFoundError, InvalidValueError
from .house import House
from .reports import ReportGenerator
from .sensors import Sensor, TemperatureSensor
from .values import Energy


class Controller:
    """Central control unit of a smart home."""

    # Sorting options: name -> function that gives the sort key of a device.
    _SORT_KEYS = {
        "power": lambda d: d.current_power,
        "status": lambda d: (d.is_on, d.current_power),
        "name": lambda d: d.name.lower(),
        "rated_power": lambda d: d.power_watts,
    }

    def __init__(self, house: House, rules=None) -> None:
        self._house = house  # association: the controller *uses* a house
        self._rules = list(rules or [])

    @property
    def house(self) -> House:
        return self._house

    @property
    def rules(self) -> tuple:
        return tuple(self._rules)

    def add_rule(self, rule) -> None:
        self._rules.append(rule)

    @property
    def reports(self) -> ReportGenerator:
        return ReportGenerator(self._house.event_log)

    # ---- finding devices -------------------------------------------------
    def find_device(self, device_id: str) -> Device:
        for device in self._house.all_devices:
            if device.device_id == device_id:
                return device
        raise DeviceNotFoundError(f"No device with id {device_id}.")

    def find_sensor(self, sensor_id: str) -> Sensor:
        for sensor in self._house.all_sensors:
            if sensor.sensor_id == sensor_id:
                return sensor
        raise DeviceNotFoundError(f"No sensor with id {sensor_id}.")

    def find_devices_by_name(self, text: str) -> list[Device]:
        text = text.lower()
        return [d for d in self._house.all_devices if text in d.name.lower()]

    def devices_of_type(self, device_class: type) -> list[Device]:
        return [d for d in self._house.all_devices if isinstance(d, device_class)]

    def sort_devices(self, by: str = "power", descending: bool = True) -> list[Device]:
        """Sort devices by 'power' (current usage), 'status', 'name' or 'rated_power'."""
        try:
            key = self._SORT_KEYS[by]
        except KeyError:
            raise InvalidValueError(
                f"Cannot sort by {by!r}; choose one of {', '.join(self._SORT_KEYS)}.") from None
        return sorted(self._house.all_devices, key=key, reverse=descending)

    # ---- switching -------------------------------------------------------
    def turn_on_room(self, room_name: str) -> None:
        for device in self._house.get_room(room_name):
            device.turn_on()

    def turn_off_room(self, room_name: str) -> None:
        for device in self._house.get_room(room_name):
            device.turn_off()

    def turn_off_all(self) -> None:
        for device in self._house.all_devices:
            device.turn_off()

    # ---- sensors -> devices ---------------------------------------------
    def update_thermostats(self) -> None:
        """Send the average temperature of each room to the thermostats of that room."""
        for room in self._house:
            readings = [s.value for s in room.sensors_of_type(TemperatureSensor)
                        if s.value is not None]
            if not readings:
                continue
            average = sum(readings) / len(readings)
            for thermostat in room.devices_of_type(Thermostat):
                thermostat.update_current_temperature(average)

    def run_automation(self) -> list[str]:
        """Apply every automation rule (polymorphic `apply` call)."""
        actions = []
        for rule in self._rules:
            actions.extend(rule.apply(self._house))
        return actions

    # ---- simulation ------------------------------------------------------
    def simulate(self, hours: int, step_hours: int = 1) -> Energy:
        """Let time pass: every step runs the rules and logs each device's energy use."""
        if isinstance(hours, bool) or not isinstance(hours, int) or hours <= 0:
            raise InvalidValueError("Hours must be a positive whole number.")
        if hours > 24 * 62:
            raise InvalidValueError("Simulate at most 62 days at once.")
        if step_hours <= 0:
            raise InvalidValueError("Step must be positive.")
        clock = self._house.clock
        total = Energy.zero()
        elapsed = 0
        while elapsed < hours:
            step = min(step_hours, hours - elapsed)
            self.update_thermostats()
            self.run_automation()
            for device in self._house.all_devices:
                total = total + device.consume(step)   # polymorphic energy calculation
            if hasattr(clock, "advance"):
                clock.advance(hours=step)
            elapsed += step
        return total

    # ---- reporting -------------------------------------------------------
    def status_report(self) -> str:
        lines = [f"=== {self._house} ==="]
        for room in self._house:
            lines.append(f"\n{room}")
            for device in room:
                # Polymorphism: str(device) calls the status() of the real subclass.
                lines.append(f"   {device}")
            for sensor in room.sensors:
                lines.append(f"   {sensor}")
        return "\n".join(lines)
