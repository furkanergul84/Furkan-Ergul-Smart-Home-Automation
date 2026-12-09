"""Sample data used by the console demo and by the web app on first start."""

from __future__ import annotations

from datetime import datetime

from .clock import SimulatedClock
from .devices import AlarmSystem, Camera, Light, Thermostat
from .house import House
from .sensors import MotionSensor, SmokeSensor, TemperatureSensor

DEMO_START = datetime(2026, 11, 28, 8, 0)


def build_demo_house(clock=None) -> House:
    """Create a sample house with rooms, devices and sensors."""
    house = House("My Smart Home", clock or SimulatedClock(DEMO_START))

    living_room = house.add_room("Living Room")
    living_room.add_device(Light("Ceiling Light", power_watts=60))
    living_room.add_device(Light("Reading Lamp", power_watts=15, brightness=40))
    living_room.add_device(Thermostat("Living Thermostat", target_temperature=22))
    living_room.add_sensor(TemperatureSensor("Living Temp Sensor"))
    living_room.add_sensor(SmokeSensor("Living Smoke Sensor"))

    bedroom = house.add_room("Bedroom")
    bedroom.add_device(Light("Bedside Lamp", power_watts=8, brightness=30))
    bedroom.add_device(Thermostat("Bedroom Thermostat", target_temperature=19))
    bedroom.add_sensor(TemperatureSensor("Bedroom Temp Sensor"))

    entrance = house.add_room("Entrance")
    entrance.add_device(Camera("Door Camera"))
    entrance.add_device(AlarmSystem("Main Alarm"))
    entrance.add_sensor(MotionSensor("Door Motion Sensor"))

    return house
