import json
import tempfile
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from smart_home import (
    AlarmSystem,
    Camera,
    Controller,
    Device,
    Energy,
    House,
    InvalidValueError,
    Light,
    Money,
    MotionSensor,
    PersistenceError,
    SimulatedClock,
    SmokeSensor,
    TemperatureSensor,
    Thermostat,
    load_tariff,
)
from smart_home.analytics import Analytics
from smart_home.anomaly import (
    AnomalyDetector,
    EnergySpikeRule,
    FrequentToggleRule,
    TemperatureOutlierRule,
)
from smart_home.automation import EmergencyRule, ScheduleRule
from smart_home.billing import BillCalculator
from smart_home.notifications import OutboxNotifier
from smart_home.storage import JsonRepository
from smart_home.tariff import Tariff, TariffTier

START = datetime(2026, 12, 1, 0, 0)


def new_house():
    return House("Test", SimulatedClock(START))


class TestPolymorphism(unittest.TestCase):
    def test_each_device_type_computes_energy_differently(self):
        light = Light("L", power_watts=100, brightness=50)
        heater = Thermostat("T", power_watts=1000, target_temperature=22)
        camera = Camera("C", power_watts=10)
        alarm = AlarmSystem("A", power_watts=4)
        for device in (light, heater, camera, alarm):
            device.turn_on()
        heater.update_current_temperature(25)       # warm room -> not heating
        alarm.arm()
        alarm.trigger("test")
        # same polymorphic call, four different results
        self.assertEqual(light.energy_for(1), Energy("0.05"))
        self.assertEqual(heater.energy_for(1), Energy(0))
        self.assertEqual(camera.energy_for(1), Energy("0.004"))      # stand-by 40 %
        self.assertEqual(alarm.energy_for(1), Energy("0.034"))       # 4 W + 30 W siren
        camera.start_recording()
        self.assertEqual(camera.energy_for(1), Energy("0.01"))

    def test_generic_settings_interface(self):
        light, camera = Light("L"), Camera("C")
        camera.turn_on()
        for device, name, value in ((light, "brightness", "30"), (camera, "recording", "on")):
            device.apply_setting(name, value)      # no type checks in the caller
        self.assertEqual(light.brightness, 30)
        self.assertTrue(camera.is_recording)
        with self.assertRaises(InvalidValueError):
            light.apply_setting("colour", "red")
        with self.assertRaises(InvalidValueError):
            light.apply_setting("brightness", "bright")

    def test_factory_uses_registry(self):
        self.assertIn("Thermostat", Device.available_types())
        device = Device.create("Light", "Hall Light", "25")
        self.assertIsInstance(device, Light)
        self.assertEqual(device.power_watts, 25)
        with self.assertRaises(InvalidValueError):
            Device.create("Toaster", "x")


class TestPersistence(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "home.json"

    def tearDown(self):
        self.folder.cleanup()

    def test_save_and_load_round_trip(self):
        house = new_house()
        room = house.add_room("Living")
        lamp = Light("Lamp", power_watts=60, brightness=70)
        room.add_device(lamp)
        sensor = TemperatureSensor("Temp")
        room.add_sensor(sensor)
        lamp.turn_on()
        sensor.record(21.5)
        Controller(house).simulate(3)
        JsonRepository(self.path).save(house)

        loaded = JsonRepository(self.path).load()
        loaded_lamp = loaded.get_room("living").get_device(lamp.device_id)
        self.assertTrue(loaded_lamp.is_on)
        self.assertEqual(loaded_lamp.brightness, 70)
        self.assertEqual(len(loaded.event_log), len(house.event_log))
        self.assertEqual(loaded.event_log.total_energy(), house.event_log.total_energy())
        self.assertEqual(loaded.clock.now(), datetime(2026, 12, 1, 3, 0))
        # types survive the JSON round trip
        event = loaded.event_log.events[-1]
        self.assertIsInstance(event.timestamp, datetime)
        self.assertIsInstance(event.value, Decimal)
        # loaded objects keep logging to the loaded history
        loaded_lamp.turn_off()
        self.assertEqual(len(loaded.event_log), len(house.event_log) + 1)

    def test_dates_and_decimals_stored_as_strings(self):
        house = new_house()
        house.add_room("R").add_device(Light("L"))
        house.all_devices[0].turn_on()
        Controller(house).simulate(1)
        JsonRepository(self.path).save(house)
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertIsInstance(raw["events"][-1]["value"], str)
        self.assertIsInstance(raw["events"][-1]["timestamp"], str)

    def test_missing_file_returns_none(self):
        self.assertIsNone(JsonRepository(self.path).load())

    def test_corrupt_file_raises_and_is_kept_aside(self):
        self.path.write_text("{ broken", encoding="utf-8")
        with self.assertRaises(PersistenceError):
            JsonRepository(self.path).load()
        self.assertTrue(self.path.with_suffix(".json.corrupt").exists())

    def test_invalid_content_raises_persistence_error(self):
        self.path.write_text(json.dumps({"name": "x", "clock": "not a date", "rooms": []}),
                             encoding="utf-8")
        with self.assertRaises(PersistenceError):
            JsonRepository(self.path).load()


class TestBilling(unittest.TestCase):
    def setUp(self):
        tariff = Tariff([TariffTier(Decimal(150), Money("2.0767")), TariffTier(None, Money("3.1150"))],
                        "0.20", "test", "2026-10-01")
        self.calc = BillCalculator(tariff)

    def test_documented_example_two_tiers(self):
        bill = self.calc.calculate(Energy(200), "2026-12")
        self.assertEqual([line.amount for line in bill.lines], [Money("311.51"), Money("155.75")])
        self.assertEqual(bill.subtotal, Money("467.26"))
        self.assertEqual(bill.vat, Money("93.45"))
        self.assertEqual(bill.total, Money("560.71"))

    def test_boundary_exactly_first_tier(self):
        bill = self.calc.calculate(Energy(150))
        self.assertEqual(len(bill.lines), 1)
        self.assertEqual(bill.subtotal, Money("311.51"))

    def test_zero_consumption(self):
        self.assertEqual(self.calc.calculate(Energy(0)).total, Money(0))

    def test_monthly_bills_from_history(self):
        house = House("H", SimulatedClock(datetime(2026, 11, 30, 22, 0)))
        heater = Thermostat("Heater", power_watts=1000)
        house.add_room("R").add_device(heater)
        heater.turn_on()
        heater.update_current_temperature(10)
        Controller(house).simulate(4)                 # 2 h in Nov, 2 h in Dec
        bills = self.calc.monthly_bills(house.event_log)
        self.assertEqual([b.period for b in bills], ["2026-11", "2026-12"])
        self.assertEqual(bills[0].energy, Energy(2))

    def test_bundled_tariff_is_usable(self):
        tariff, _ = load_tariff()
        self.assertGreater(BillCalculator(tariff).calculate(Energy(10)).total, Money(0))


class TestAnomalyDetection(unittest.TestCase):
    def test_energy_spike(self):
        house = new_house()
        lamp = Light("Lamp", power_watts=100, brightness=10)
        house.add_room("R").add_device(lamp)
        lamp.turn_on()
        controller = Controller(house)
        controller.simulate(6)
        lamp.brightness = 100                      # 10x more energy per hour
        controller.simulate(1)
        found = EnergySpikeRule(factor=3, min_history=5).check(house.event_log.events)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].source_name, "Lamp")

    def test_steady_use_is_not_an_anomaly(self):
        house = new_house()
        lamp = Light("Lamp")
        house.add_room("R").add_device(lamp)
        lamp.turn_on()
        Controller(house).simulate(24)
        self.assertEqual(AnomalyDetector().detect(house.event_log), [])

    def test_frequent_toggle(self):
        house = new_house()
        lamp = Light("Lamp")
        house.add_room("R").add_device(lamp)
        for _ in range(4):                          # 8 switches in 8 minutes
            lamp.toggle()
            house.clock.advance(minutes=1)
            lamp.toggle()
            house.clock.advance(minutes=1)
        found = FrequentToggleRule(max_switches=6, window_minutes=60).check(house.event_log.events)
        self.assertEqual(len(found), 1)

    def test_temperature_outlier(self):
        house = new_house()
        sensor = TemperatureSensor("Temp")
        house.add_room("R").add_sensor(sensor)
        for value in (21, 21.5, 20.5, 21, 35):
            sensor.record(value)
        found = TemperatureOutlierRule(max_deviation=8).check(house.event_log.events)
        self.assertEqual(len(found), 1)
        self.assertIn("35", found[0].message)

    def test_rule_parameters_are_validated(self):
        with self.assertRaises(InvalidValueError):
            EnergySpikeRule(factor=0.5)
        with self.assertRaises(InvalidValueError):
            FrequentToggleRule(max_switches=0)


class TestStage3Automation(unittest.TestCase):
    def setUp(self):
        self.house = new_house()
        entrance = self.house.add_room("Entrance")
        self.alarm = AlarmSystem("Alarm")
        self.camera = Camera("Cam")
        self.smoke = SmokeSensor("Smoke")
        self.motion = MotionSensor("Motion")
        for device in (self.alarm, self.camera):
            entrance.add_device(device)
        for sensor in (self.smoke, self.motion):
            entrance.add_sensor(sensor)
        self.outbox = OutboxNotifier()
        self.controller = Controller(self.house, [EmergencyRule(self.outbox, "owner@example.com")])

    def test_fire_triggers_alarm_records_and_sends_snapshot(self):
        self.smoke.record(45)
        self.controller.run_automation()
        self.assertTrue(self.alarm.is_triggered)
        self.assertTrue(self.camera.is_recording)
        self.assertEqual(len(self.outbox.messages), 1)
        message = self.outbox.messages[0]
        self.assertEqual(message["to"], "owner@example.com")
        self.assertTrue(message["attachment"]["file"].endswith(".jpg"))
        self.controller.run_automation()           # still smoky: no duplicate message
        self.assertEqual(len(self.outbox.messages), 1)

    def test_motion_only_counts_when_armed(self):
        self.motion.record(True)
        self.controller.run_automation()
        self.assertFalse(self.alarm.is_triggered)
        self.alarm.turn_on()
        self.alarm.arm()
        self.controller.run_automation()
        self.assertTrue(self.alarm.is_triggered)

    def test_schedule_across_midnight(self):
        lamp = Light("Porch")
        self.house.add_room("Garden").add_device(lamp)
        rule = ScheduleRule(lamp.device_id, on_hour=22, off_hour=2)
        self.assertTrue(rule.should_be_on(23))
        self.assertTrue(rule.should_be_on(1))
        self.assertFalse(rule.should_be_on(12))
        self.house.clock.set(datetime(2026, 12, 1, 22, 0))
        rule.apply(self.house)
        self.assertTrue(lamp.is_on)
        with self.assertRaises(InvalidValueError):
            ScheduleRule(lamp.device_id, 25, 3)


class TestAnalytics(unittest.TestCase):
    def test_top3_and_peak_hour(self):
        house = new_house()
        room = house.add_room("R")
        devices = [Light(f"L{w}", power_watts=w) for w in (10, 40, 20, 30)]
        for device in devices:
            room.add_device(device)
            device.turn_on()
        Controller(house).simulate(2)
        top = Analytics(house.event_log).top_devices_by_energy(3)
        self.assertEqual([name for name, _ in top], ["L40", "L30", "L20"])
        self.assertEqual(Analytics(house.event_log).most_active_room(), ("R", 4))

    def test_empty_history(self):
        analytics = Analytics(new_house().event_log)
        self.assertEqual(analytics.top_devices_by_energy(), [])
        self.assertIsNone(analytics.peak_consumption_hour())
        self.assertIsNone(analytics.busiest_hour())


if __name__ == "__main__":
    unittest.main()
