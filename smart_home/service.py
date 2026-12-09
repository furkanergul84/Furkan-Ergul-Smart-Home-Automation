"""Application service: one object that wires everything together.

The web layer only talks to `HomeService`. It loads the house from JSON
(or builds the demo house), owns the controller with its automation
rules, the tariff, the bill calculator and the anomaly detector, and saves
the house after every change. Errors from the domain are NOT caught here;
they travel up to the web layer, which shows them to the user.
"""

from __future__ import annotations

from pathlib import Path

from .analytics import Analytics
from .anomaly import AnomalyDetector
from .automation import EmergencyRule, HeatingRule
from .billing import BillCalculator
from .controller import Controller
from .demo import build_demo_house
from .exceptions import PersistenceError
from .notifications import OutboxNotifier
from .storage import JsonRepository
from .tariff import DEFAULT_TARIFF_PATH, load_tariff

DEFAULT_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "home.json"
ALERT_TARGET = "owner@example.com"


class HomeService:
    def __init__(self, data_path=DEFAULT_DATA_PATH, tariff_path=DEFAULT_TARIFF_PATH) -> None:
        self.warnings: list[str] = []
        self._repository = JsonRepository(data_path)
        try:
            house = self._repository.load()
        except PersistenceError as error:
            self.warnings.append(f"{error} - the broken file was kept as .corrupt, "
                                 "starting with demo data.")
            house = None
        self.house = house or build_demo_house()
        self.notifier = OutboxNotifier("e-mail")
        self.controller = Controller(self.house, rules=[
            HeatingRule(threshold=19.0, hysteresis=1.0),
            EmergencyRule(self.notifier, ALERT_TARGET, smoke_threshold=30.0),
        ])
        tariff, warning = load_tariff(tariff_path)
        if warning:
            self.warnings.append(warning)
        self.billing = BillCalculator(tariff)
        self.detector = AnomalyDetector()
        if house is None:
            self.save()

    @property
    def analytics(self) -> Analytics:
        return Analytics(self.house.event_log)

    def save(self) -> None:
        self._repository.save(self.house)

    def reset_demo(self) -> None:
        self.house = build_demo_house()
        self.controller = Controller(self.house, rules=list(self.controller.rules))
        self.save()
