# Smart Home Automation System

[![Tests](https://github.com/furkanergul84/Furkan-Ergul-Smart-Home-Automation/actions/workflows/tests.yml/badge.svg)](https://github.com/furkanergul84/Furkan-Ergul-Smart-Home-Automation/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

**Course:** Object Based Programming (2019G0005), İstanbul Esenyurt University
**Lecturer:** Dr. Coşkun Şahin
**Student:** Furkan Ergül
**Project:** #8 Smart Home Automation System – Stage 1 (midterm), Stage 2 and Stage 3 (final)

A smart home simulation written in Python with Object-Oriented Programming:
devices and sensors in rooms, a full event history, automation rules,
energy reports with a tiered electricity bill, anomaly detection, JSON
persistence and a small Flask web interface.

| Document | Content |
|---|---|
| [Report_01.md](Report_01.md) | Stage 1 – architecture, OOP principles per class, UML |
| [Report_02.md](Report_02.md) | Stage 2 & 3 – implementation, algorithms, OOP principles, **updated UML** |

---

## 1. Setup

Requirements: **Python 3.10+** and Flask (only needed for the web interface).

```bash
git clone https://github.com/furkanergul84/Furkan-Ergul-Smart-Home-Automation.git
cd Furkan-Ergul-Smart-Home-Automation
pip install -r requirements.txt
```

## 2. Run

### Web interface (data entry, management, reporting)

```bash
python -m web.app
```

Open **http://127.0.0.1:5000** in the browser.

| Page | What you can do |
|---|---|
| **Home** `/` | list rooms/devices/sensors, switch devices on/off, change settings (brightness, target temperature, recording, armed), enter sensor readings, add rooms/devices/sensors, simulate N hours, reset demo data |
| **History** `/events` | search the event log by date range, event type, room, name and value range |
| **Report** `/report` | monthly energy summary per room, tiered electricity bill with VAT, running total |
| **Analytics** `/analytics` | top-3 devices by energy, peak/busiest hour, most active room, anomalies, alert outbox |

Data is saved automatically to `data/home.json` after every change and
loaded again on the next start (the file is created with demo data on the
first start; a corrupt file is moved to `home.json.corrupt` and the app
starts with demo data instead of crashing).

### Console demo

```bash
python main.py
```

Prints every feature step by step with section titles (`STAGE 1 …`,
`STAGE 2 …`, `STAGE 3 …`).

### Tests

```bash
python -m unittest -v
```

96 unit tests (value objects, history/search/reports, tariff loading,
polymorphism, persistence round-trip, billing, anomaly rules, automation,
analytics and the web routes). They also run on GitHub Actions on every push.

### Suggested presentation flow

1. `python main.py` – show the console output section by section.
2. `python -m web.app` – on the home page enter **16** for *Living Temp Sensor*
   (heater turns on automatically), then **45** for *Living Smoke Sensor*
   (alarm, camera snapshot, alert e-mail), then simulate **48** hours.
3. Open **Report** (bill) and **Analytics** (top-3, anomalies, outbox).
4. Show the code: `smart_home/values.py`, `devices.py`, `events.py`, `billing.py`, `anomaly.py`.

---

## 3. Features and where they are

| Requirement (final assignment) | Implementation |
|---|---|
| 1. Core operations + operation log | every state change is an `Event` in `EventLog` with time, type, value and resulting state – `events.py`, `devices.py`, `sensors.py` |
| 2. Value object + operator overloading | immutable `Energy` (kWh) and `Money` (TRY) with `+ - * == <`, unit checks – `values.py` |
| 3. Encapsulation + validation | private state, read-only properties, validating setters, custom errors |
| 4. Search & filtering | `EventLog.search()` – date range, type, room, kind, name text, numeric range |
| 5. Iterative calculation + summary | `total_energy()`, `running_energy()`, `ReportGenerator.monthly_summary()` – `reports.py` |
| 6. External reference data | `data/tariff.json` (dated mock tariff) loaded by `load_tariff()` with fallback – `tariff.py` |
| 7. Inheritance + polymorphism | `Device` → Light/Thermostat/Camera/AlarmSystem with different `current_power`, `settings()`, `apply_setting()`; rule hierarchies |
| 8. Custom exceptions | `exceptions.py`; caught in the web layer and shown to the user |
| 9. Persistence | `to_dict/from_dict` on every model + `JsonRepository` – `storage.py` |
| 10. Unit tests | `tests/` – 96 tests |
| 11. Domain computation | tiered monthly electricity bill with VAT and explicit rounding – `billing.py` |
| 12. Anomaly detection | `EnergySpikeRule`, `FrequentToggleRule`, `TemperatureOutlierRule` – `anomaly.py` |
| 13. Web interface | Flask app with list/create/update/report/analytics pages – `web/` |
| 14. Analytics | top-3 devices, peak hour, busiest hour, most active room – `analytics.py` |
| 15. Documentation | this README, `Report_02.md` with updated UML, docstrings, `requirements.txt` |
| Project-specific | heating automation (temperature < threshold → heater on), energy per room, device sorting, schedule engine, fire / break-in detection with camera snapshot sent to a pre-defined target |

## 4. Project structure

```text
.
├── main.py                  # console demonstration of all stages
├── requirements.txt         # flask
├── data/
│   └── tariff.json          # external reference data (electricity tariff)
├── smart_home/              # domain model (no web code inside)
│   ├── values.py            # Energy, Money (immutable value objects)
│   ├── exceptions.py        # custom exception hierarchy
│   ├── clock.py             # SystemClock, SimulatedClock
│   ├── events.py            # Event, EventType, EventLog (history, search, totals)
│   ├── devices.py           # Device (abstract) + Light, Thermostat, Camera, AlarmSystem
│   ├── sensors.py           # Sensor (abstract) + Temperature/Motion/Smoke sensors
│   ├── room.py, house.py    # Room (aggregation), House (composition)
│   ├── controller.py        # Controller facade: switching, sorting, automation, simulation
│   ├── automation.py        # HeatingRule, ScheduleRule, EmergencyRule
│   ├── notifications.py     # Notifier (abstract), OutboxNotifier (simulated e-mail)
│   ├── reports.py           # monthly / daily summaries
│   ├── tariff.py            # tariff loading with fallback
│   ├── billing.py           # tiered bill calculation
│   ├── anomaly.py           # rule-based anomaly detection
│   ├── analytics.py         # top-3, peak hour, most active room
│   ├── storage.py           # JsonRepository (save/load)
│   ├── demo.py              # demo house
│   └── service.py           # HomeService: wires everything for the web app
├── web/
│   ├── app.py               # Flask routes
│   └── templates/           # HTML pages
├── tests/                   # unittest suite
├── Report_01.md             # Stage 1 report
└── Report_02.md             # Stage 2 & 3 report
```
