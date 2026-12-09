import tempfile
import unittest
from pathlib import Path

try:
    from web.app import create_app
except ImportError:          # Flask not installed -> skip web tests only
    create_app = None


@unittest.skipIf(create_app is None, "Flask is not installed")
class TestWebInterface(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.data = Path(self.folder.name) / "home.json"
        self.app = create_app(self.data)
        self.client = self.app.test_client()
        self.service = self.app.config["SERVICE"]

    def tearDown(self):
        self.folder.cleanup()

    def test_all_pages_render(self):
        for url in ("/", "/events", "/report", "/analytics"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_create_room_and_device_then_list(self):
        self.client.post("/rooms", data={"name": "Kitchen"})
        self.client.post("/devices", data={"type": "Light", "room": "Kitchen",
                                           "name": "Kitchen Light", "power": "40"})
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("Kitchen Light", page)
        self.assertTrue(self.data.exists())          # saved after the change

    def test_update_device_and_enter_reading(self):
        light = next(d for d in self.service.house.all_devices if d.name == "Ceiling Light")
        self.client.post(f"/devices/{light.device_id}/toggle")
        self.client.post(f"/devices/{light.device_id}/settings",
                         data={"setting": "brightness", "value": "55"})
        self.assertTrue(light.is_on)
        self.assertEqual(light.brightness, 55)
        sensor = next(s for s in self.service.house.all_sensors if s.name == "Living Temp Sensor")
        self.client.post(f"/sensors/{sensor.sensor_id}/reading", data={"value": "16"})
        self.assertEqual(sensor.value, 16.0)

    def test_invalid_input_shows_error_and_keeps_state(self):
        light = next(d for d in self.service.house.all_devices if d.name == "Ceiling Light")
        response = self.client.post(f"/devices/{light.device_id}/settings",
                                    data={"setting": "brightness", "value": "999"},
                                    follow_redirects=True)
        self.assertIn("between 0 and 100", response.get_data(as_text=True))
        self.assertEqual(light.brightness, 100)

    def test_simulation_feeds_report_and_survives_restart(self):
        self.client.post("/simulate", data={"hours": "48"})
        self.assertIn("TRY", self.client.get("/report").get_data(as_text=True))
        restarted = create_app(self.data).config["SERVICE"]
        self.assertEqual(len(restarted.house.event_log), len(self.service.house.event_log))

    def test_event_search_with_bad_range_shows_error(self):
        page = self.client.get("/events?min=10&max=1").get_data(as_text=True)
        self.assertIn("must not be greater", page)


if __name__ == "__main__":
    unittest.main()
