"""Devices of the smart home.

`Device` is an abstract base class. It holds everything that is common to
all devices (id, name, power, on/off state, event logging, energy use).
Concrete device types (Light, Thermostat, Camera, AlarmSystem) inherit from
it and add their own behaviour.

Every state-changing method writes an Event into the house's EventLog
(when the device has been placed in a room of a house).
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from .events import EventType
from .exceptions import DeviceOffError, InvalidValueError
from .values import Energy


class Device(ABC):
    """Abstract base class of every smart home device."""

    # Class attribute: shared by all devices, used to give each one a unique id.
    _id_counter = 0
    # Registry of concrete device classes, filled automatically by __init_subclass__.
    _registry: dict[str, type] = {}
    ICON = "🔌"   # shown in the web UI; every subclass overrides it

    def __init_subclass__(cls, **kwargs) -> None:
        """Every concrete subclass registers itself (used by the factory and by loading)."""
        super().__init_subclass__(**kwargs)
        Device._registry[cls.__name__] = cls

    @classmethod
    def available_types(cls) -> list[str]:
        return sorted(Device._registry)

    @classmethod
    def create(cls, type_name: str, name: str, power_watts=None) -> Device:
        """Factory method: build a device from its type name (no if/elif chain)."""
        try:
            device_class = Device._registry[type_name]
        except KeyError:
            raise InvalidValueError(f"Unknown device type: {type_name!r}.") from None
        if power_watts in (None, ""):
            return device_class(name)
        try:
            power = float(power_watts)
        except (TypeError, ValueError):
            raise InvalidValueError("Power must be a number.") from None
        return device_class(name, power)

    def __init__(self, name: str, power_watts: float) -> None:
        if not isinstance(name, str) or not name.strip():
            raise InvalidValueError("Device name cannot be empty.")
        if isinstance(power_watts, bool) or not isinstance(power_watts, (int, float)):
            raise InvalidValueError("Power must be a number.")
        if power_watts < 0:
            raise InvalidValueError("Power consumption cannot be negative.")

        # "Protected" attributes (leading underscore) -> encapsulation.
        self._device_id = Device._generate_id()
        self._name = name.strip()
        self._power_watts = float(power_watts)
        self._is_on = False
        self._event_log = None   # set by Room.add_device()
        self._room_name = ""

    # ------------------------------------------------------------------ #
    # Class method: works on the class itself, not on one object.
    # ------------------------------------------------------------------ #
    @classmethod
    def _generate_id(cls) -> str:
        Device._id_counter += 1
        return f"DEV-{Device._id_counter:03d}"

    # ------------------------------------------------------------------ #
    # Read-only properties (getters without setters)
    # ------------------------------------------------------------------ #
    @property
    def device_id(self) -> str:
        return self._device_id

    @property
    def name(self) -> str:
        return self._name

    @property
    def power_watts(self) -> float:
        """Rated power of the device when it is ON."""
        return self._power_watts

    @property
    def is_on(self) -> bool:
        return self._is_on

    @property
    def room_name(self) -> str:
        return self._room_name

    @property
    def current_power(self) -> float:
        """Power the device is consuming right now (0 when OFF)."""
        return self._power_watts if self._is_on else 0.0

    # ------------------------------------------------------------------ #
    # Event logging
    # ------------------------------------------------------------------ #
    def attach(self, event_log, room_name: str) -> None:
        """Connect the device to the history of the room/house it is placed in."""
        self._event_log = event_log
        self._room_name = room_name

    def detach(self) -> None:
        self._event_log = None
        self._room_name = ""

    def state_summary(self) -> str:
        return f"{'ON' if self._is_on else 'OFF'} | {self.status()}"

    def _emit(self, event_type: EventType, value=None, unit: str = "",
              description: str = "") -> None:
        """Write one event; does nothing if the device is not in a house yet."""
        if self._event_log is not None:
            self._event_log.record(event_type, self._device_id, self._name,
                                   self.device_type, self._room_name, value, unit,
                                   self.state_summary(), description)

    # ------------------------------------------------------------------ #
    # Common behaviour
    # ------------------------------------------------------------------ #
    def turn_on(self) -> None:
        if not self._is_on:
            self._is_on = True
            self._emit(EventType.POWER_ON, description="turned on")

    def turn_off(self) -> None:
        if self._is_on:
            self._is_on = False
            self._emit(EventType.POWER_OFF, description="turned off")

    def toggle(self) -> None:
        if self._is_on:
            self.turn_off()
        else:
            self.turn_on()

    def energy_for(self, hours) -> Energy:
        """Energy the device would use in `hours` with its current state.

        Template method: the formula is written once here, but
        `current_power` is overridden by the subclasses, so every device
        type computes its consumption in its own way (polymorphism).
        """
        return Energy.from_power(self.current_power, hours)

    def consume(self, hours) -> Energy:
        """Simulate `hours` of operation and log the energy used."""
        energy = self.energy_for(hours)
        if energy:
            self._emit(EventType.ENERGY_USED, energy.kwh, "kWh",
                       f"{hours} h at {self.current_power:.1f} W")
        return energy

    # ------------------------------------------------------------------ #
    # Generic settings interface (used by the web UI without type checks)
    # ------------------------------------------------------------------ #
    def settings(self) -> dict[str, str]:
        """Adjustable settings of this device type: {name: current value}."""
        return {}

    def apply_setting(self, name: str, value: str) -> None:
        """Change one setting given as text (e.g. from a web form)."""
        raise InvalidValueError(f"{self.device_type} has no setting {name!r}.")

    # ------------------------------------------------------------------ #
    # Persistence
    # ------------------------------------------------------------------ #
    def to_dict(self) -> dict:
        data = {"type": type(self).__name__, "id": self._device_id, "name": self._name,
                "power_watts": self._power_watts, "is_on": self._is_on}
        data.update(self._extra_state())
        return data

    def _extra_state(self) -> dict:
        """Hook for subclasses: additional fields to save."""
        return {}

    def _restore_extra_state(self, data: dict) -> None:
        """Hook for subclasses: restore the additional fields."""

    @classmethod
    def from_dict(cls, data: dict) -> Device:
        """Rebuild a device of the right subclass from saved data (no events are logged)."""
        try:
            device_class = Device._registry[data["type"]]
            device = device_class(data["name"], data["power_watts"])
            device._restore_id(str(data["id"]))
            device._is_on = bool(data.get("is_on", False))
            device._restore_extra_state(data)
        except KeyError as error:
            raise InvalidValueError(f"Saved device is missing field {error}.") from None
        return device

    def _restore_id(self, device_id: str) -> None:
        self._device_id = device_id
        try:   # keep the counter ahead of loaded ids so new ids stay unique
            Device._id_counter = max(Device._id_counter, int(device_id.split("-")[1]))
        except (IndexError, ValueError):
            pass

    def _require_on(self, action: str) -> None:
        """Helper used by subclasses: raise an error if the device is OFF."""
        if not self._is_on:
            raise DeviceOffError(f"Cannot {action}: '{self._name}' is OFF.")

    # ------------------------------------------------------------------ #
    # Abstract members: every subclass MUST implement these.
    # ------------------------------------------------------------------ #
    @property
    @abstractmethod
    def device_type(self) -> str:
        """Human readable type name, e.g. 'Light'."""

    @abstractmethod
    def status(self) -> str:
        """Device specific status text, e.g. 'brightness 80%'."""

    # ------------------------------------------------------------------ #
    # Magic (dunder) methods
    # ------------------------------------------------------------------ #
    def __str__(self) -> str:
        state = "ON " if self._is_on else "OFF"
        return f"[{self.device_type:<11}] {self._name:<20} {state} | {self.status()}"

    def __repr__(self) -> str:
        return f"{type(self).__name__}(id={self._device_id!r}, name={self._name!r})"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Device) and self._device_id == other._device_id

    def __hash__(self) -> int:
        return hash(self._device_id)


class Light(Device):
    """A dimmable light."""

    ICON = "💡"

    def __init__(self, name: str, power_watts: float = 10, brightness: int = 100) -> None:
        super().__init__(name, power_watts)  # call the parent constructor
        self._brightness = 0
        self.brightness = brightness  # goes through the validating setter

    @property
    def device_type(self) -> str:
        return "Light"

    @property
    def brightness(self) -> int:
        return self._brightness

    @brightness.setter
    def brightness(self, value: int) -> None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise InvalidValueError("Brightness must be a number.")
        if not 0 <= value <= 100:
            raise InvalidValueError("Brightness must be between 0 and 100.")
        if int(value) != self._brightness:
            self._brightness = int(value)
            self._emit(EventType.SETTING_CHANGED, self._brightness, "%", "brightness")

    @property
    def current_power(self) -> float:
        # Overridden: a dimmed light uses proportionally less power.
        return super().current_power * self._brightness / 100

    def status(self) -> str:
        return f"brightness {self._brightness}%"

    def settings(self) -> dict[str, str]:
        return {"brightness": str(self._brightness)}

    def apply_setting(self, name: str, value: str) -> None:
        if name != "brightness":
            super().apply_setting(name, value)
        self.brightness = _parse_number(value, "Brightness")

    def _extra_state(self) -> dict:
        return {"brightness": self._brightness}

    def _restore_extra_state(self, data: dict) -> None:
        self._brightness = int(data.get("brightness", 100))


class Thermostat(Device):
    """Controls the heater of a room according to a target temperature."""

    ICON = "🌡️"

    MIN_TEMP = 5.0
    MAX_TEMP = 35.0

    def __init__(self, name: str, power_watts: float = 2000,
                 target_temperature: float = 21.0) -> None:
        super().__init__(name, power_watts)
        self._target_temperature = 0.0
        self.target_temperature = target_temperature
        self._current_temperature = None  # unknown until a sensor reports

    @property
    def device_type(self) -> str:
        return "Thermostat"

    @property
    def target_temperature(self) -> float:
        return self._target_temperature

    @target_temperature.setter
    def target_temperature(self, value: float) -> None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise InvalidValueError("Target temperature must be a number.")
        if not self.MIN_TEMP <= value <= self.MAX_TEMP:
            raise InvalidValueError(
                f"Target temperature must be between {self.MIN_TEMP} and {self.MAX_TEMP} °C."
            )
        if float(value) != self._target_temperature:
            self._target_temperature = float(value)
            self._emit(EventType.SETTING_CHANGED, value, "°C", "target temperature")

    @property
    def current_temperature(self):
        return self._current_temperature

    def update_current_temperature(self, value: float) -> None:
        """Called with the latest room temperature (e.g. from a sensor)."""
        self._current_temperature = float(value)

    @property
    def is_heating(self) -> bool:
        """The heater runs only if the thermostat is ON and the room is too cold."""
        return (
            self._is_on
            and self._current_temperature is not None
            and self._current_temperature < self._target_temperature
        )

    @property
    def current_power(self) -> float:
        # Overridden: the thermostat only consumes power while heating.
        return self._power_watts if self.is_heating else 0.0

    def status(self) -> str:
        current = "?" if self._current_temperature is None else f"{self._current_temperature:.1f}"
        heating = "heating" if self.is_heating else "idle"
        return f"target {self._target_temperature:.1f}°C, now {current}°C, {heating}"

    def settings(self) -> dict[str, str]:
        return {"target_temperature": f"{self._target_temperature:.1f}"}

    def apply_setting(self, name: str, value: str) -> None:
        if name != "target_temperature":
            super().apply_setting(name, value)
        self.target_temperature = _parse_number(value, "Target temperature")

    def _extra_state(self) -> dict:
        return {"target_temperature": self._target_temperature,
                "current_temperature": self._current_temperature}

    def _restore_extra_state(self, data: dict) -> None:
        self._target_temperature = float(data.get("target_temperature", 21.0))
        current = data.get("current_temperature")
        self._current_temperature = None if current is None else float(current)


class Camera(Device):
    """A security camera that can record.

    Power profile: in stand-by (ON, not recording) it uses 40% of its rated
    power; while recording (encoder + infrared) it uses 100%.
    """

    STANDBY_FACTOR = 0.4
    ICON = "📷"

    def __init__(self, name: str, power_watts: float = 5) -> None:
        super().__init__(name, power_watts)
        self._is_recording = False
        self._snapshot_count = 0

    @property
    def current_power(self) -> float:
        if not self._is_on:
            return 0.0
        return self._power_watts if self._is_recording else self._power_watts * self.STANDBY_FACTOR

    def capture_snapshot(self, reason: str) -> dict:
        """Simulate grabbing a picture; returns its metadata (file is not really written)."""
        self._require_on("capture a snapshot")
        self._snapshot_count += 1
        moment = self._event_log.clock.now() if self._event_log is not None else None
        stamp = moment.strftime("%Y%m%d_%H%M%S") if moment else "manual"
        snapshot = {"camera": self._name, "file": f"{self._device_id}_{stamp}_{self._snapshot_count}.jpg",
                    "reason": reason, "time": moment.isoformat() if moment else ""}
        self._emit(EventType.SETTING_CHANGED, description=f"snapshot {snapshot['file']}")
        return snapshot

    @property
    def device_type(self) -> str:
        return "Camera"

    @property
    def is_recording(self) -> bool:
        return self._is_recording

    def start_recording(self) -> None:
        self._require_on("start recording")
        if not self._is_recording:
            self._is_recording = True
            self._emit(EventType.SETTING_CHANGED, description="recording started")

    def stop_recording(self) -> None:
        if self._is_recording:
            self._is_recording = False
            self._emit(EventType.SETTING_CHANGED, description="recording stopped")

    def turn_off(self) -> None:
        # Overridden: a camera that is switched off also stops recording.
        self.stop_recording()
        super().turn_off()

    def status(self) -> str:
        return "recording" if self._is_recording else "not recording"

    def settings(self) -> dict[str, str]:
        return {"recording": "on" if self._is_recording else "off"}

    def apply_setting(self, name: str, value: str) -> None:
        if name != "recording":
            super().apply_setting(name, value)
        if _parse_switch(value):
            self.start_recording()
        else:
            self.stop_recording()

    def _extra_state(self) -> dict:
        return {"is_recording": self._is_recording}

    def _restore_extra_state(self, data: dict) -> None:
        self._is_recording = bool(data.get("is_recording", False)) and self._is_on


class AlarmSystem(Device):
    """A house alarm that can be armed and triggered.

    Power profile: rated power while ON; when triggered the siren adds
    SIREN_WATTS on top of it.
    """

    SIREN_WATTS = 30.0
    ICON = "🚨"

    def __init__(self, name: str, power_watts: float = 3) -> None:
        super().__init__(name, power_watts)
        self._is_armed = False
        self._is_triggered = False
        self._trigger_reason = None

    @property
    def current_power(self) -> float:
        base = super().current_power
        return base + self.SIREN_WATTS if self._is_triggered else base

    @property
    def device_type(self) -> str:
        return "Alarm"

    @property
    def is_armed(self) -> bool:
        return self._is_armed

    @property
    def is_triggered(self) -> bool:
        return self._is_triggered

    @property
    def trigger_reason(self):
        return self._trigger_reason

    def arm(self) -> None:
        self._require_on("arm the alarm")
        if not self._is_armed:
            self._is_armed = True
            self._emit(EventType.SETTING_CHANGED, description="armed")

    def disarm(self) -> None:
        was_active = self._is_armed or self._is_triggered
        self._is_armed = False
        self._is_triggered = False
        self._trigger_reason = None
        if was_active:
            self._emit(EventType.SETTING_CHANGED, description="disarmed")

    def trigger(self, reason: str) -> bool:
        """Trigger the alarm. Returns True only if the alarm was armed."""
        if not (self._is_on and self._is_armed):
            return False
        self._is_triggered = True
        self._trigger_reason = reason
        self._emit(EventType.ALARM, description=reason)
        return True

    def turn_off(self) -> None:
        # Overridden: switching the alarm off also disarms it.
        self.disarm()
        super().turn_off()

    def status(self) -> str:
        if self._is_triggered:
            return f"!!! TRIGGERED: {self._trigger_reason}"
        return "armed" if self._is_armed else "disarmed"

    def settings(self) -> dict[str, str]:
        return {"armed": "on" if self._is_armed else "off"}

    def apply_setting(self, name: str, value: str) -> None:
        if name != "armed":
            super().apply_setting(name, value)
        if _parse_switch(value):
            self.arm()
        else:
            self.disarm()

    def _extra_state(self) -> dict:
        return {"is_armed": self._is_armed, "is_triggered": self._is_triggered,
                "trigger_reason": self._trigger_reason}

    def _restore_extra_state(self, data: dict) -> None:
        self._is_armed = bool(data.get("is_armed", False))
        self._is_triggered = bool(data.get("is_triggered", False))
        self._trigger_reason = data.get("trigger_reason")


def _parse_number(value, what: str) -> float:
    try:
        return float(str(value).strip().replace(",", "."))
    except ValueError:
        raise InvalidValueError(f"{what} must be a number, got {value!r}.") from None


def _parse_switch(value) -> bool:
    text = str(value).strip().lower()
    if text in ("on", "true", "1", "yes"):
        return True
    if text in ("off", "false", "0", "no"):
        return False
    raise InvalidValueError(f"Expected on/off, got {value!r}.")
