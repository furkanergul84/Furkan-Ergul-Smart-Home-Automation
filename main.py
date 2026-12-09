"""Console demonstration of the Smart Home Automation System.

Run with:  python main.py
"""

import sys
from datetime import datetime

from smart_home import (
    AlarmSystem,
    Camera,
    Controller,
    DeviceOffError,
    EventType,
    HeatingRule,
    House,
    InvalidValueError,
    Light,
    MotionSensor,
    SimulatedClock,
    SmokeSensor,
    TemperatureSensor,
    Thermostat,
    load_tariff,
)


def build_demo_house(clock=None) -> House:
    """Create a sample house with rooms, devices and sensors."""
    house = House("My Smart Home", clock or SimulatedClock(datetime(2026, 11, 28, 8, 0)))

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


def section(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # show °C on Windows
    house = build_demo_house()
    controller = Controller(house, rules=[HeatingRule(threshold=20)])
    living = house.get_room("Living Room")

    section("STAGE 1 - Structure and basic operations")
    controller.turn_on_room("Entrance")
    controller.devices_of_type(Camera)[0].start_recording()
    controller.devices_of_type(AlarmSystem)[0].arm()
    living.get_device(controller.find_devices_by_name("ceiling")[0].device_id).turn_on()
    print(controller.status_report())

    section("STAGE 2 - Validation (encapsulation protects the objects)")
    lamp = controller.find_devices_by_name("reading")[0]
    try:
        lamp.brightness = 150
    except InvalidValueError as error:
        print(f"InvalidValueError -> {error}  (brightness is still {lamp.brightness}%)")
    try:
        Camera("Spare Camera").start_recording()
    except DeviceOffError as error:
        print(f"DeviceOffError    -> {error}")

    section("STAGE 2 - Automation rule: temperature < threshold -> heater ON")
    living.sensors_of_type(TemperatureSensor)[0].record(17.5)
    house.get_room("Bedroom").sensors_of_type(TemperatureSensor)[0].record(21.0)
    for action in controller.run_automation():
        print("  ", action)

    section("STAGE 2 - Simulate 3 days (energy of every device is logged hourly)")
    total = controller.simulate(72)
    print(f"Energy used: {total}   |   events in history: {len(house.event_log)}")

    section("STAGE 2 - Devices sorted by current power")
    for device in controller.sort_devices("power"):
        print(f"   {device.device_type:<11} {device.name:<20} {device.current_power:8.1f} W")

    section("STAGE 2 - Search: Living Room energy events between 0.05 and 1 kWh, 29 Nov")
    found = house.event_log.search(rooms=["living room"], event_types=[EventType.ENERGY_USED],
                                   start=datetime(2026, 11, 29), end=datetime(2026, 11, 29, 23, 59),
                                   min_value="0.05", max_value="1")
    print(f"{len(found)} events, first 3:")
    for event in found[:3]:
        print("  ", event)

    section("STAGE 2 - Monthly summary (computed by iterating over the history)")
    print(controller.reports.format_monthly())
    print(f"\nRunning total after last event: {house.event_log.running_energy()[-1][1]}")

    section("STAGE 2 - External reference data")
    tariff, warning = load_tariff()
    print(tariff)
    if warning:
        print("WARNING:", warning)


if __name__ == "__main__":
    main()
