"""Sensors of the smart home.

A sensor only *measures* something; it does not act. `Sensor` is an
abstract base class; each concrete sensor decides which values are valid
and in which unit they are measured.
"""

from abc import ABC, abstractmethod

from .events import EventType
from .exceptions import InvalidValueError


class Sensor(ABC):
    """Abstract base class of every sensor."""

    _id_counter = 0
    _registry: dict = {}
    ICON = "📟"

    def __init_subclass__(cls, **kwargs) -> None:
        super().__init_subclass__(**kwargs)
        Sensor._registry[cls.__name__] = cls

    @classmethod
    def available_types(cls) -> list:
        return sorted(Sensor._registry)

    @classmethod
    def create(cls, type_name: str, name: str):
        """Factory method: build a sensor from its type name."""
        try:
            return Sensor._registry[type_name](name)
        except KeyError:
            raise InvalidValueError(f"Unknown sensor type: {type_name!r}.") from None

    def to_dict(self) -> dict:
        return {"type": type(self).__name__, "id": self._sensor_id,
                "name": self._name, "value": self._value}

    @classmethod
    def from_dict(cls, data: dict):
        try:
            sensor = Sensor._registry[data["type"]](data["name"])
            sensor._sensor_id = str(data["id"])
            try:
                Sensor._id_counter = max(Sensor._id_counter, int(sensor._sensor_id.split("-")[1]))
            except (IndexError, ValueError):
                pass
            if data.get("value") is not None:
                sensor._validate(data["value"])
                sensor._value = data["value"]
        except KeyError as error:
            raise InvalidValueError(f"Saved sensor is missing field {error}.") from None
        return sensor

    @property
    def input_hint(self) -> str:
        """Placeholder text for a web form field."""
        return self.unit

    def parse(self, text: str):
        """Convert text from a form into a value of the right type for this sensor."""
        try:
            return float(str(text).strip().replace(",", "."))
        except ValueError:
            raise InvalidValueError(f"{self.kind} reading must be a number, got {text!r}.") from None

    def __init__(self, name: str) -> None:
        if not isinstance(name, str) or not name.strip():
            raise InvalidValueError("Sensor name cannot be empty.")
        Sensor._id_counter += 1
        self._sensor_id = f"SEN-{Sensor._id_counter:03d}"
        self._name = name.strip()
        self._value = None  # last measured value, None = no reading yet
        self._event_log = None  # set by Room.add_sensor()
        self._room_name = ""

    @property
    def sensor_id(self) -> str:
        return self._sensor_id

    @property
    def name(self) -> str:
        return self._name

    @property
    def value(self):
        return self._value

    @property
    def kind(self) -> str:
        return type(self).__name__

    def attach(self, event_log, room_name: str) -> None:
        self._event_log = event_log
        self._room_name = room_name

    def detach(self) -> None:
        self._event_log = None
        self._room_name = ""

    def record(self, value) -> None:
        """Store a new reading after it has been validated by the subclass.

        An invalid reading raises InvalidValueError and the previous value
        is kept (state is preserved). Every valid reading is logged.
        """
        self._validate(value)
        self._value = value
        if self._event_log is not None:
            numeric = int(value) if isinstance(value, bool) else value
            self._event_log.record(EventType.SENSOR_READING, self._sensor_id, self._name,
                                   self.kind, self._room_name, numeric, self.unit,
                                   str(value), "reading")

    # ---- abstract members ----------------------------------------------
    @property
    @abstractmethod
    def unit(self) -> str:
        """Unit of the measured value, e.g. '°C'."""

    @abstractmethod
    def _validate(self, value) -> None:
        """Raise InvalidValueError if `value` is not a valid reading."""

    # ---- representation --------------------------------------------------
    def __str__(self) -> str:
        shown = "no data" if self._value is None else f"{self._value}{self.unit}"
        return f"<{type(self).__name__}> {self._name}: {shown}"

    def __repr__(self) -> str:
        return f"{type(self).__name__}(id={self._sensor_id!r}, name={self._name!r})"


class TemperatureSensor(Sensor):
    """Measures air temperature in °C."""

    ICON = "🌡️"

    MIN_VALUE = -50.0
    MAX_VALUE = 100.0

    @property
    def unit(self) -> str:
        return "°C"

    def _validate(self, value) -> None:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise InvalidValueError("Temperature must be a number.")
        if not self.MIN_VALUE <= value <= self.MAX_VALUE:
            raise InvalidValueError(
                f"Temperature must be between {self.MIN_VALUE} and {self.MAX_VALUE} °C."
            )


class MotionSensor(Sensor):
    """Detects movement: True = motion detected, False = no motion."""

    ICON = "🏃"

    @property
    def input_hint(self) -> str:
        return "yes / no"

    def parse(self, text: str):
        # Overridden: motion readings are yes/no, not numbers.
        value = str(text).strip().lower()
        if value in ("1", "true", "yes", "on", "motion"):
            return True
        if value in ("0", "false", "no", "off", "none"):
            return False
        raise InvalidValueError("Motion reading must be yes/no.")

    @property
    def unit(self) -> str:
        return ""

    def _validate(self, value) -> None:
        if not isinstance(value, bool):
            raise InvalidValueError("Motion value must be True or False.")


class SmokeSensor(Sensor):
    """Measures smoke density as a percentage (0-100)."""

    ICON = "💨"

    @property
    def unit(self) -> str:
        return "%"

    def _validate(self, value) -> None:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise InvalidValueError("Smoke level must be a number.")
        if not 0 <= value <= 100:
            raise InvalidValueError("Smoke level must be between 0 and 100.")
