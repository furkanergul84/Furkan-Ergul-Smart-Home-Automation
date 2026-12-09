"""Console demonstration of the Smart Home Automation System.

Run with:  python main.py
"""

import sys
import tempfile
from datetime import datetime
from pathlib import Path

from smart_home.demo import build_demo_house
from smart_home import (
    Analytics,
    AnomalyDetector,
    BillCalculator,
    EmergencyRule,
    JsonRepository,
    OutboxNotifier,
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

    section("STAGE 3 - Polymorphism: one call, four different energy formulas")
    for device in house.all_devices:
        print(f"   {device.device_type:<11} {device.name:<20} 1 h -> {device.energy_for(1)}")

    section("STAGE 3 - Tiered monthly bill (domain computation)")
    for bill in BillCalculator(tariff).monthly_bills(house.event_log):
        print(bill)

    section("STAGE 3 - Anomaly detection (parameterized rules)")
    lamp.brightness = 10
    lamp.turn_on()
    controller.simulate(6)
    lamp.brightness = 100          # sudden 10x higher consumption
    controller.simulate(1)
    for anomaly in AnomalyDetector().detect(house.event_log) or ["no anomalies"]:
        print("  ", anomaly)

    section("STAGE 3 - Emergency: smoke detected -> alarm, camera snapshot, alert")
    outbox = OutboxNotifier("e-mail")
    controller.add_rule(EmergencyRule(outbox, "owner@example.com", smoke_threshold=30))
    living.sensors_of_type(SmokeSensor)[0].record(45)
    for action in controller.run_automation():
        print("  ", action)
    for message in outbox.messages:
        print(f"   OUTBOX -> {message['to']}: {message['message']} [{message['attachment']['file']}]")

    controller.simulate(2)          # the siren now uses extra power
    print("   after the alarm:")
    for anomaly in AnomalyDetector().detect(house.event_log)[-1:]:
        print("  ", anomaly)

    section("STAGE 3 - Analytics")
    stats = Analytics(house.event_log).summary()
    for name, energy in stats["top_devices"]:
        print(f"   top device: {name:<20} {energy}")
    print(f"   peak consumption hour: {stats['peak_hour'][0]:02d}:00, "
          f"most active room: {stats['most_active_room'][0]}")

    section("STAGE 3 - Persistence: save, reload and compare")
    with tempfile.TemporaryDirectory() as folder:
        repository = JsonRepository(Path(folder) / "home.json")
        repository.save(house)
        loaded = repository.load()
        print(f"   saved {len(house.event_log)} events, loaded {len(loaded.event_log)} events; "
              f"total energy equal: {loaded.event_log.total_energy() == house.event_log.total_energy()}")


if __name__ == "__main__":
    main()
