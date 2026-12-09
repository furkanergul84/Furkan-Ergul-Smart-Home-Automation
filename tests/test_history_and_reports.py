import json
import tempfile
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from smart_home import (
    Controller,
    Energy,
    EventType,
    HeatingRule,
    House,
    InvalidValueError,
    Light,
    SimulatedClock,
    TemperatureSensor,
    Thermostat,
    load_tariff,
)

START = datetime(2026, 11, 30, 20, 0)


def build_house():
    clock = SimulatedClock(START)
    house = House("Test", clock)
    living = house.add_room("Living")
    lamp = Light("Living Lamp", power_watts=100)
    heater = Thermostat("Living Thermostat", power_watts=2000, target_temperature=22)
    sensor = TemperatureSensor("Living Temp")
    living.add_device(lamp)
    living.add_device(heater)
    living.add_sensor(sensor)
    bedroom = house.add_room("Bedroom")
    bed_lamp = Light("Bed Lamp", power_watts=10)
    bedroom.add_device(bed_lamp)
    return house, clock, lamp, heater, sensor, bed_lamp


class TestOperationLog(unittest.TestCase):
    def test_every_state_change_is_logged_with_resulting_state(self):
        house, clock, lamp, *_ = build_house()
        lamp.turn_on()
        lamp.brightness = 40
        lamp.turn_off()
        events = house.event_log.events
        self.assertEqual([e.event_type for e in events],
                         [EventType.POWER_ON, EventType.SETTING_CHANGED, EventType.POWER_OFF])
        self.assertEqual(events[1].value, Decimal(40))
        self.assertIn("brightness 40%", events[1].resulting_state)
        self.assertEqual(events[0].timestamp, START)
        self.assertEqual(events[0].room, "Living")

    def test_no_event_when_state_does_not_change(self):
        house, clock, lamp, *_ = build_house()
        lamp.turn_off()            # already off
        self.assertEqual(len(house.event_log), 0)

    def test_invalid_operation_keeps_state_and_log(self):
        house, clock, lamp, *_ = build_house()
        with self.assertRaises(InvalidValueError):
            lamp.brightness = 500
        self.assertEqual(lamp.brightness, 100)
        self.assertEqual(len(house.event_log), 0)

    def test_history_is_read_only_copy(self):
        house, *_ = build_house()
        self.assertIsInstance(house.event_log.events, tuple)


class TestSearch(unittest.TestCase):
    def setUp(self):
        self.house, self.clock, self.lamp, self.heater, self.sensor, self.bed_lamp = build_house()
        self.controller = Controller(self.house)
        self.lamp.turn_on()
        self.bed_lamp.turn_on()
        self.controller.simulate(3)            # 20:00 -> 23:00, logs energy
        self.sensor.record(18.0)

    def test_filter_by_type(self):
        energy = self.house.event_log.search(event_types=[EventType.ENERGY_USED])
        self.assertEqual(len(energy), 6)       # 2 lamps x 3 hours

    def test_filter_by_room_case_insensitive(self):
        result = self.house.event_log.search(rooms=["BEDROOM"], event_types=[EventType.ENERGY_USED])
        self.assertEqual({e.source_name for e in result}, {"Bed Lamp"})

    def test_filter_by_date_range(self):
        result = self.house.event_log.search(start=datetime(2026, 11, 30, 21, 0),
                                             end=datetime(2026, 11, 30, 21, 59),
                                             event_types=[EventType.ENERGY_USED])
        self.assertEqual(len(result), 2)

    def test_filter_by_numeric_range(self):
        # living lamp uses 0.1 kWh per hour, bed lamp 0.01 kWh
        result = self.house.event_log.search(min_value="0.05", max_value="1",
                                             event_types=[EventType.ENERGY_USED])
        self.assertTrue(result)
        self.assertTrue(all(e.source_name == "Living Lamp" for e in result))

    def test_combined_three_dimensions(self):
        result = self.house.event_log.search(rooms=["living"], event_types=[EventType.ENERGY_USED],
                                             start=datetime(2026, 11, 30, 22, 0))
        self.assertEqual(len(result), 1)

    def test_empty_result(self):
        self.assertEqual(self.house.event_log.search(text="does-not-exist"), [])

    def test_invalid_ranges_rejected(self):
        with self.assertRaises(InvalidValueError):
            self.house.event_log.search(start=datetime(2026, 12, 2), end=datetime(2026, 12, 1))
        with self.assertRaises(InvalidValueError):
            self.house.event_log.search(min_value=10, max_value=1)


class TestIterativeCalculations(unittest.TestCase):
    def test_running_total_and_monthly_summary(self):
        house, clock, lamp, heater, sensor, bed_lamp = build_house()
        controller = Controller(house)
        lamp.turn_on()                          # 100 W
        controller.simulate(6)                  # 30 Nov 20:00 -> 1 Dec 02:00
        running = house.event_log.running_energy()
        self.assertEqual(running[-1][1], Energy("0.6"))
        self.assertEqual(house.event_log.total_energy(), Energy("0.6"))

        months = {s.period: s for s in controller.reports.monthly_summary()}
        self.assertEqual(months["2026-11"].energy, Energy("0.4"))   # 20,21,22,23 h
        self.assertEqual(months["2026-12"].energy, Energy("0.2"))   # 00,01 h
        self.assertEqual(months["2026-11"].energy_by_room["Living"], Energy("0.4"))

    def test_total_is_computed_from_history(self):
        house, clock, lamp, *_ = build_house()
        lamp.turn_on()
        Controller(house).simulate(2)
        lamp.brightness = 50                    # changes power but not the past
        self.assertEqual(house.event_log.total_energy(), Energy("0.2"))


class TestAutomationAndSorting(unittest.TestCase):
    def test_heating_rule_turns_heater_on_below_threshold(self):
        house, clock, lamp, heater, sensor, _ = build_house()
        controller = Controller(house, rules=[HeatingRule(threshold=20)])
        sensor.record(17.0)
        actions = controller.run_automation()
        self.assertTrue(heater.is_on)
        self.assertEqual(len(actions), 1)
        sensor.record(23.0)
        controller.run_automation()
        self.assertFalse(heater.is_on)

    def test_sort_devices_by_power(self):
        house, clock, lamp, heater, sensor, bed_lamp = build_house()
        lamp.turn_on()
        bed_lamp.turn_on()
        ordered = Controller(house).sort_devices("power")
        self.assertEqual(ordered[0], lamp)
        with self.assertRaises(InvalidValueError):
            Controller(house).sort_devices("colour")

    def test_simulate_rejects_bad_hours(self):
        house, *_ = build_house()
        for bad in (0, -1, 1.5, "3"):
            with self.subTest(bad=bad), self.assertRaises(InvalidValueError):
                Controller(house).simulate(bad)


class TestTariffReferenceData(unittest.TestCase):
    def test_bundled_tariff_loads(self):
        tariff, warning = load_tariff()
        self.assertIsNone(warning)
        self.assertFalse(tariff.is_fallback)
        self.assertEqual(tariff.currency, "TRY")

    def test_missing_file_uses_fallback(self):
        tariff, warning = load_tariff(Path(tempfile.gettempdir()) / "no_such_tariff.json")
        self.assertTrue(tariff.is_fallback)
        self.assertIn("not found", warning)

    def test_corrupt_and_invalid_files_use_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            corrupt = Path(folder) / "corrupt.json"
            corrupt.write_text("{ not json", encoding="utf-8")
            invalid = Path(folder) / "invalid.json"
            invalid.write_text(json.dumps({"tiers": [{"up_to_kwh": "100", "price_per_kwh": "-1"}]}),
                               encoding="utf-8")
            for path in (corrupt, invalid):
                tariff, warning = load_tariff(path)
                self.assertTrue(tariff.is_fallback)
                self.assertIsNotNone(warning)


if __name__ == "__main__":
    unittest.main()
