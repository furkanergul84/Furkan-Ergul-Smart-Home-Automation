"""Smart Home Automation System - OOP course project (Stages 1-3)."""

from .automation import AutomationRule, HeatingRule
from .clock import SimulatedClock, SystemClock
from .controller import Controller
from .devices import AlarmSystem, Camera, Device, Light, Thermostat
from .events import Event, EventLog, EventType
from .exceptions import (
    DeviceNotFoundError,
    DeviceOffError,
    DuplicateError,
    IncompatibleUnitError,
    InvalidValueError,
    PersistenceError,
    SmartHomeError,
)
from .house import House
from .reports import PeriodSummary, ReportGenerator
from .room import Room
from .sensors import MotionSensor, Sensor, SmokeSensor, TemperatureSensor
from .tariff import Tariff, TariffTier, load_tariff
from .values import Energy, Money

__all__ = [
    "Controller",
    "Device", "Light", "Thermostat", "Camera", "AlarmSystem",
    "Sensor", "TemperatureSensor", "MotionSensor", "SmokeSensor",
    "Room", "House",
    "Energy", "Money",
    "Event", "EventLog", "EventType",
    "SimulatedClock", "SystemClock",
    "AutomationRule", "HeatingRule",
    "ReportGenerator", "PeriodSummary",
    "Tariff", "TariffTier", "load_tariff",
    "SmartHomeError", "InvalidValueError", "IncompatibleUnitError", "DeviceOffError",
    "DeviceNotFoundError", "DuplicateError", "PersistenceError",
]
