"""Automation rules: the house reacts to sensor readings by itself.

Every rule implements the same `apply(house)` method (abstract base class
`AutomationRule`); the controller runs a list of rules without knowing
their concrete types. New rules can be added without changing the
controller (open/closed principle).
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from .devices import AlarmSystem, Camera, Thermostat
from .exceptions import DeviceNotFoundError, InvalidValueError
from .sensors import MotionSensor, SmokeSensor, TemperatureSensor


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


class ScheduleRule(AutomationRule):
    """Simple scheduling engine: a device is ON between on_hour and off_hour every day.

    Works across midnight too, e.g. on_hour=18, off_hour=2 -> ON 18:00-01:59.
    """

    def __init__(self, device_id: str, on_hour: int, off_hour: int) -> None:
        for hour in (on_hour, off_hour):
            if isinstance(hour, bool) or not isinstance(hour, int) or not 0 <= hour <= 23:
                raise InvalidValueError("Hours must be whole numbers between 0 and 23.")
        if on_hour == off_hour:
            raise InvalidValueError("On and off hour must be different.")
        self._device_id = device_id
        self._on_hour = on_hour
        self._off_hour = off_hour

    @property
    def name(self) -> str:
        return f"Schedule {self._device_id} {self._on_hour:02d}:00-{self._off_hour:02d}:00"

    def should_be_on(self, hour: int) -> bool:
        if self._on_hour < self._off_hour:
            return self._on_hour <= hour < self._off_hour
        return hour >= self._on_hour or hour < self._off_hour   # crosses midnight

    def apply(self, house) -> list[str]:
        device = next((d for d in house.all_devices if d.device_id == self._device_id), None)
        if device is None:
            raise DeviceNotFoundError(f"Scheduled device {self._device_id} does not exist.")
        hour = house.clock.now().hour
        if self.should_be_on(hour) and not device.is_on:
            device.turn_on()
            return [f"{hour:02d}:00 schedule -> {device.name} ON"]
        if not self.should_be_on(hour) and device.is_on:
            device.turn_off()
            return [f"{hour:02d}:00 schedule -> {device.name} OFF"]
        return []


class EmergencyRule(AutomationRule):
    """Fire / break-in detection.

    * fire:     any SmokeSensor reading >= smoke_threshold (%)
    * break-in: a MotionSensor reports motion while an alarm is armed

    Reaction: trigger the alarm(s), make every camera record and take a
    snapshot, and send the snapshot to the pre-defined target through the
    injected Notifier (e-mail / WhatsApp / MMS).
    """

    def __init__(self, notifier, target: str, smoke_threshold: float = 30.0) -> None:
        if not 0 < smoke_threshold <= 100:
            raise InvalidValueError("Smoke threshold must be between 0 and 100 %.")
        if not isinstance(target, str) or not target.strip():
            raise InvalidValueError("A notification target is required.")
        self._notifier = notifier
        self._target = target.strip()
        self._smoke_threshold = smoke_threshold

    @property
    def name(self) -> str:
        return f"Emergency (smoke >= {self._smoke_threshold:.0f}%, motion while armed)"

    def _detect(self, house) -> list[str]:
        reasons = []
        alarms = [d for d in house.all_devices if isinstance(d, AlarmSystem)]
        armed = any(a.is_armed for a in alarms)
        for room in house:
            for sensor in room.sensors_of_type(SmokeSensor):
                if sensor.value is not None and sensor.value >= self._smoke_threshold:
                    reasons.append(f"FIRE: smoke {sensor.value}% in {room.name}")
            for sensor in room.sensors_of_type(MotionSensor):
                if armed and sensor.value is True:
                    reasons.append(f"BREAK-IN: motion in {room.name}")
        return reasons

    def apply(self, house) -> list[str]:
        reasons = self._detect(house)
        if not reasons:
            return []
        alarms = [d for d in house.all_devices if isinstance(d, AlarmSystem)]
        if alarms and all(a.is_triggered for a in alarms):
            return []                  # already handled, do not spam messages every hour
        reason = "; ".join(reasons)
        actions = []
        for alarm in alarms:
            if not alarm.is_on:
                alarm.turn_on()
            if not alarm.is_armed:
                alarm.arm()            # a fire must always sound the siren
            if alarm.trigger(reason):
                actions.append(f"{alarm.name} TRIGGERED ({reason})")
        snapshots = []
        for camera in (d for d in house.all_devices if isinstance(d, Camera)):
            camera.turn_on()
            camera.start_recording()
            snapshots.append(camera.capture_snapshot(reason))
        for snapshot in snapshots or [None]:
            self._notifier.send(self._target, "Smart Home ALERT", reason, snapshot)
            actions.append(f"alert sent to {self._target}"
                           + (f" with {snapshot['file']}" if snapshot else ""))
        return actions
