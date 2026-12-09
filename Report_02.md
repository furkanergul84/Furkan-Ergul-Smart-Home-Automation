# Report 02 – Smart Home Automation System (Stage 2 & Stage 3)

**Student:** Furkan Ergül
**Course:** Object Based Programming (2019G0005) – Dr. Coşkun Şahin
**Assignment:** Final – Stage 2 (Basic implementation) and Stage 3 (Advanced application)

This report explains how the Stage 1 architecture ([Report_01.md](Report_01.md))
was extended, which OOP principles are used in the new classes, how the
algorithms work, and shows the updated UML diagram.

---

## 1. Design idea

Following the recommendations of the assignment:

1. **Core model first, web last.** All logic lives in the `smart_home` package;
   the Flask app (`web/app.py`) only reads forms and calls methods.
2. **Value objects frozen early.** `Energy` and `Money` were written and
   tested first; everything else (reports, bills, analytics) builds on them.
3. **State changes only through methods.** No outside code sets
   `device._is_on` or appends to a list; collections are returned as tuples.
4. **History is first-class data.** Every change becomes an immutable `Event`
   in the `EventLog`. Running totals, monthly reports, search, bills,
   analytics and anomaly detection all **iterate over this list**.
5. **Persistence before web.** `to_dict/from_dict` + `JsonRepository` exist
   below the web layer; the web app saves after every action.
6. **Tests in parallel.** 96 `unittest` tests, written together with the features.

### Deviations from the Stage 1 design (documented)

| Stage 1 | Now | Reason |
|---|---|---|
| `House` had only rooms | `House` also owns one `EventLog` and a clock | history must be shared by all rooms |
| `Room(name)` | `Room(name, event_log)` and devices/sensors are *attached* to the log when added | so every device logs into its house's history |
| `Controller.update_thermostats()` was the only automation | automation moved to `AutomationRule` subclasses; controller runs them polymorphically | open/closed principle |
| power was a float | energy and money are value objects (`Energy`, `Money`) | no primitive obsession, unit safety |

---

## 2. Updated UML class diagram

```mermaid
classDiagram
    direction LR

    class Energy {
        <<value object, frozen>>
        +Decimal kwh
        +zero()$ Energy
        +from_power(watts, hours)$ Energy
        +add(other) Energy
        +sub(other) Energy
        +mul(factor) Energy
    }
    class Money {
        <<value object, frozen>>
        +Decimal amount
        +str currency
        +add(other) Money
        +sub(other) Money
        +mul(factor) Money
        +rounded() Money
    }

    class Device {
        <<abstract>>
        #str _device_id
        #bool _is_on
        #EventLog _event_log
        +device_type str*
        +status() str*
        +current_power float
        +turn_on()
        +turn_off()
        +energy_for(hours) Energy
        +consume(hours) Energy
        +settings() dict
        +apply_setting(name, value)
        +create(type, name, power)$ Device
        +to_dict() dict
        +from_dict(data)$ Device
    }
    class Light
    class Thermostat
    class Camera {
        +capture_snapshot(reason) dict
    }
    class AlarmSystem {
        +arm()
        +trigger(reason) bool
    }
    Device <|-- Light
    Device <|-- Thermostat
    Device <|-- Camera
    Device <|-- AlarmSystem

    class Sensor {
        <<abstract>>
        +record(value)
        +parse(text)
        #_validate(value)*
        +unit str*
    }
    Sensor <|-- TemperatureSensor
    Sensor <|-- MotionSensor
    Sensor <|-- SmokeSensor

    class Event {
        <<frozen>>
        +int event_id
        +datetime timestamp
        +EventType event_type
        +str room
        +Decimal value
        +str resulting_state
    }
    class EventLog {
        -list _events
        +record(...) Event
        +search(start, end, types, rooms, kinds, text, min, max) list
        +total_energy() Energy
        +running_energy() list
    }
    EventLog "1" *-- "0..*" Event

    class House {
        +add_room(name) Room
        +to_dict() dict
        +from_dict(data)$ House
    }
    class Room {
        +add_device(device)
        +add_sensor(sensor)
    }
    House "1" *-- "0..*" Room
    House "1" *-- "1" EventLog
    Room "1" o-- "0..*" Device
    Room "1" o-- "0..*" Sensor
    Device ..> EventLog : logs to
    Sensor ..> EventLog : logs to

    class Controller {
        +simulate(hours) Energy
        +run_automation() list
        +sort_devices(by) list
        +find_device(id) Device
    }
    Controller --> House
    Controller o-- AutomationRule

    class AutomationRule {
        <<abstract>>
        +apply(house) list*
    }
    AutomationRule <|-- HeatingRule
    AutomationRule <|-- ScheduleRule
    AutomationRule <|-- EmergencyRule
    EmergencyRule --> Notifier
    class Notifier {
        <<abstract>>
        +send(target, subject, message, attachment)*
    }
    Notifier <|-- OutboxNotifier

    class AnomalyRule {
        <<abstract>>
        +check(events) list*
    }
    AnomalyRule <|-- EnergySpikeRule
    AnomalyRule <|-- FrequentToggleRule
    AnomalyRule <|-- TemperatureOutlierRule
    AnomalyDetector o-- AnomalyRule

    class Tariff {
        +tiers tuple
        +vat_rate Decimal
        +from_dict(data)$ Tariff
        +fallback()$ Tariff
    }
    class BillCalculator {
        +calculate(energy, period) Bill
        +monthly_bills(log) list
    }
    BillCalculator --> Tariff
    ReportGenerator --> EventLog
    Analytics --> EventLog
    JsonRepository ..> House : save / load
    HomeService --> Controller
    HomeService --> JsonRepository
    HomeService --> BillCalculator
    HomeService --> AnomalyDetector
```

`+` public, `#` protected, `-` private, `*` abstract, `$` class/static method.
Operator methods are shown as `add/sub/mul` (in Python: `__add__`, `__sub__`, `__mul__`).

---

## 3. Stage 2 – Basic implementation

### 3.1 Core operations + operation log (`events.py`, `devices.py`, `sensors.py`)
* Device operations: `turn_on/turn_off/toggle`, `brightness`, `target_temperature`,
  `start/stop_recording`, `arm/disarm/trigger`, `consume(hours)`; sensor `record(value)`.
* Each one calls the protected helper `Device._emit()` which creates an
  immutable `Event(timestamp, type, source, room, value, unit, resulting_state)`.
  Example: `2026-11-29 01:00 energy_used Living Room Ceiling Light 0.06kWh -> ON | brightness 100%`.
* An event is written **only when the state really changes** (turning on a
  device that is already on creates nothing), and an invalid operation
  raises an error **before** anything changes, so state and log stay consistent.

### 3.2 Value objects + operator overloading (`values.py`)
* `Energy(kwh)` and `Money(amount, currency)` are `@dataclass(frozen=True)`.
  Assigning `energy.kwh = 5` raises `FrozenInstanceError`.
* `__add__`, `__sub__`, `__mul__`/`__rmul__`, `__eq__`, ordering: every operator
  returns a **new** object. `Energy + Money` or `TRY + EUR` raise
  `IncompatibleUnitError`; negative energy raises `InvalidValueError`.
* `Decimal` instead of `float`: `Energy(0.1) + Energy(0.2) == Energy("0.3")`.
* Alternative constructors (`@classmethod`): `Energy.zero()`, `Energy.from_power(watts, hours)`.

### 3.3 Encapsulation + input validation
* All attributes are protected (`_name`), exposed through read-only properties.
* Validating setters (`Light.brightness`, `Thermostat.target_temperature`) reject
  wrong types (`"abc"`, `True`), out-of-range values and are also used by the constructor.
* `to_decimal()` rejects `None`, booleans, text that is not a number, `NaN`/`inf`.
* `room.devices`, `house.rooms`, `event_log.events` return **tuples** (read-only copies).

### 3.4 Search and filtering (`EventLog.search`)
Linear scan over the history, O(n). Dimensions that can be combined:
date range (`start`/`end`), event type, room, device kind, name text
(case-insensitive), numeric value range (`min_value`/`max_value`).
Empty result → empty list; `start > end` or `min > max` → `InvalidValueError`.

### 3.5 Iterative calculation + summary report (`EventLog`, `ReportGenerator`)
* `total_energy()` sums the `ENERGY_USED` events **by iterating the history**;
  there is no cached counter that could become wrong.
* `running_energy()` returns the cumulative total after each event (running balance).
* `monthly_summary()` groups events by `YYYY-MM` and totals energy per month,
  per room and per device type, plus number of events and alarms.

### 3.6 External reference data (`tariff.py`, `data/tariff.json`)
The electricity tariff (tiers, prices, VAT, **source and date**) is a static
JSON file – no live scraping. `load_tariff()` never crashes: missing file,
invalid JSON or invalid values (e.g. negative price) → built-in fallback tariff
plus a warning shown on the web page. The tariff values are **mock values for
coursework**, as stated in the file.

### 3.7 Project-specific Stage 2 items
* **Automate responses:** `HeatingRule(threshold, hysteresis)` – if the room's
  average temperature < threshold the thermostat turns on; it turns off at
  threshold + hysteresis (avoids switching every hour).
* **Energy per room:** `ReportGenerator.energy_by_room()` and the monthly summary.
* **Sort devices by activity status or power:** `Controller.sort_devices("power" | "status" | "name" | "rated_power")`
  using a dictionary of key functions instead of an if/elif chain.

---

## 4. Stage 3 – Advanced application

### 4.1 Inheritance + polymorphism
* `Device.energy_for(hours)` is written once (template method) and uses
  `current_power`, which every subclass overrides **differently**:

  | Device | `current_power` |
  |---|---|
  | Light | rated power × brightness % |
  | Thermostat | rated power only while heating (ON and room colder than target), else 0 |
  | Camera | 40 % in stand-by, 100 % while recording |
  | AlarmSystem | rated power + 30 W siren while triggered |

* `settings()` / `apply_setting(name, value)` – each device type exposes its own
  settings. The web page draws the forms from `settings()` and calls
  `apply_setting()` **without any `if type == ...`**.
* `Device.create(type_name, ...)` – factory method using a registry that each
  subclass fills automatically in `__init_subclass__`. `Device.from_dict()`
  uses the same registry to rebuild the right subclass from JSON.
* Further hierarchies: `AutomationRule.apply()`, `AnomalyRule.check()`,
  `Notifier.send()`, `Sensor._validate()` / `parse()`.

### 4.2 Custom exceptions + error handling (`exceptions.py`)
`SmartHomeError` → `InvalidValueError`, `IncompatibleUnitError`, `DeviceOffError`,
`DeviceNotFoundError`, `DuplicateError`, `PersistenceError`.
* Domain classes **raise**, they never print.
* Errors are **caught at the right layer**: the web layer (`action` decorator in
  `web/app.py`) shows them as a red message; `HomeService` catches
  `PersistenceError` on start-up; `load_tariff` converts tariff errors into a fallback.
* State is preserved: validation happens before any change (tested).

### 4.3 Data persistence (`storage.py`, `to_dict/from_dict`)
* `Device`, `Sensor`, `Room`, `House`, `Event`, `EventLog` all have `to_dict`/`from_dict`.
* Dates → ISO strings, `Decimal` → strings, enums → their value.
* `JsonRepository.save()` writes to a temp file and renames it (atomic).
* `load()`: missing file → `None` (first start); corrupt/invalid file →
  moved to `*.corrupt` and `PersistenceError`. IDs are restored and the id
  counters are moved forward so new devices never get a duplicate id.

### 4.4 Unit tests (`tests/`, 96 tests)
Normal path, boundaries, error paths, value-object math and immutability,
search with empty result and invalid ranges, iterative totals and monthly
grouping, tariff fallback, persistence round-trip and corrupt file, bill
calculation (documented example and tier boundary), every anomaly rule,
emergency and schedule rules, analytics, and the web routes (Flask test client).

### 4.5 Domain computation – tiered monthly electricity bill (`billing.py`)

```
band_i   = L_i − L_(i−1)                 (L_0 = 0, last tier unlimited)
e_i      = min(remaining kWh, band_i)
line_i   = round(e_i × price_i, 2)
subtotal = Σ line_i
VAT      = round(subtotal × vat_rate, 2)
total    = subtotal + VAT
```

* **Rate period:** one calendar month; the tier limit (150 kWh) resets every month.
* **Rounding:** `ROUND_HALF_UP` to 0.01 TRY on every printed amount, so the
  printed lines always add up to the printed total.
* **Worked example** (2.0767 / 3.1150 TRY, 150 kWh limit, 20 % VAT, 200 kWh):
  150 × 2.0767 = 311.505 → 311.51; 50 × 3.1150 = 155.75; subtotal 467.26;
  VAT 93.45; **total 560.71 TRY** (unit test `test_documented_example_two_tiers`).

### 4.6 Anomaly / rule-based detection (`anomaly.py`)

| Rule | Parameters (defaults) | Detects | Possible false positive |
|---|---|---|---|
| `EnergySpikeRule` | `factor=3.0`, `min_history=5` | hourly energy > factor × device's previous average (reported once per spike) | a lamp dimmed for days and then set to 100 % |
| `FrequentToggleRule` | `max_switches=6`, `window_minutes=60` | more than N on/off switches in a sliding time window | someone testing a new device; automation with too small hysteresis |
| `TemperatureOutlierRule` | `max_deviation=8.0`, `min_readings=3` | reading far from the sensor's previous average | sensor next to an oven or in direct sunlight |

All thresholds are constructor parameters (validated), not magic numbers.
`AnomalyDetector` runs any list of rules through the same `check()` call.

### 4.7 Project-specific Stage 3 items
* **Event-driven design:** sensor readings and device changes are events;
  automation rules react to them (`run_automation()` after each reading and each simulated hour).
* **Optimise energy usage automatically:** `HeatingRule` with hysteresis switches heaters off when warm enough.
* **Scheduling engine:** `ScheduleRule(device_id, on_hour, off_hour)` – also across midnight.
* **Emergency detection:** `EmergencyRule` – smoke ≥ threshold (fire) or motion
  while the alarm is armed (break-in) → alarm triggered, cameras record and take
  a snapshot, the snapshot is sent to a pre-defined target through a `Notifier`.
  Real e-mail/WhatsApp needs accounts and keys, so `OutboxNotifier` simulates the
  channel; a real channel only needs a new `Notifier` subclass.

### 4.8 Web interface (`web/`)
Flask, no login, no CSS framework (as allowed). Routes: list (`/`), create room/
device/sensor, update device (toggle, settings), enter sensor readings,
simulate hours, search history (`/events`), report (`/report`), analytics (`/analytics`).

### 4.9 Analytics (`analytics.py`)
Computed from the stored events: top-3 devices by energy, peak consumption hour,
busiest activity hour, most active room.

---

## 5. OOP principles – summary

| Principle | Where |
|---|---|
| Encapsulation | protected attributes + properties everywhere; validating setters; tuples instead of internal lists |
| Abstraction | `Device`, `Sensor`, `AutomationRule`, `AnomalyRule`, `Notifier` (ABCs with abstract methods) |
| Inheritance | 4 devices, 3 sensors, 3 automation rules, 3 anomaly rules, 1 notifier, exception hierarchy |
| Polymorphism | `current_power`, `energy_for`, `status`, `settings/apply_setting`, `apply`, `check`, `send`, `parse` |
| Composition | `House` → `Room`, `House` → `EventLog`, `EventLog` → `Event` |
| Aggregation | `Room` → `Device`/`Sensor`, `Controller` → rules, `AnomalyDetector` → rules |
| Dependency injection | `Controller(house, rules)`, `BillCalculator(tariff)`, `EmergencyRule(notifier, …)`, `House(name, clock)` |
| Immutability | `Energy`, `Money`, `Event`, `TariffTier`, `Bill` (frozen dataclasses) |
| Class/static methods | `Energy.zero`, `Energy.from_power`, `Device.create`, `Device.from_dict`, `Tariff.fallback`, `AnomalyDetector.default_rules` |
| Operator overloading / magic methods | `__add__`, `__sub__`, `__mul__`, `__rmul__`, `__eq__`, `__lt__`, `__len__`, `__iter__`, `__contains__`, `__str__`, `__init_subclass__` |

---

## AI Usage Statement

Claude (Anthropic, Claude Opus 5.5, via Claude Code) was used in the **source code,
unit tests, web interface and documentation (Readme.md, Report_01.md, Report_02.md)**
sections of this product. The tool was utilized via the prompt/input *"Complete
Stage 2 and Stage 3 of the Smart Home Automation System project according to the
final assignment criteria"* for the purpose of **code generation and documentation**.
The output generated has been reviewed and verified by me for technical accuracy,
safety, and originality. I bear full responsibility for the work.
