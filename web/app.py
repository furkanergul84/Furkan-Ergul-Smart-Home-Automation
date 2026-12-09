"""Minimal Flask web interface: data entry, management, reporting.

Run:  python -m web.app      then open http://127.0.0.1:5000

The web layer is thin: it reads form fields, calls the domain objects
through `HomeService`, saves, and renders a page. Domain errors
(`SmartHomeError`) are caught HERE - the layer that talks to the user -
and shown as a red message; the objects keep their previous state.
"""

from __future__ import annotations

from datetime import datetime
from functools import wraps

from flask import Flask, flash, redirect, render_template, request, url_for

from smart_home import Device, EventType, Sensor, SmartHomeError
from smart_home.service import DEFAULT_DATA_PATH, HomeService


def create_app(data_path=DEFAULT_DATA_PATH, tariff_path=None) -> Flask:
    app = Flask(__name__)
    app.secret_key = "smart-home-coursework"          # only used for flash messages
    service = HomeService(data_path, tariff_path) if tariff_path else HomeService(data_path)
    app.config["SERVICE"] = service

    def action(view):
        """Decorator for POST actions: run, save, and turn domain errors into messages."""
        @wraps(view)
        def wrapper(*args, **kwargs):
            try:
                message = view(*args, **kwargs)
                service.save()
                if message:
                    flash(message, "ok")
            except SmartHomeError as error:
                flash(str(error), "error")
            return redirect(request.referrer or url_for("index"))
        return wrapper

    @app.context_processor
    def common():
        return {"house": service.house, "warnings": service.warnings,
                "now": service.house.clock.now()}

    # ---------------------------------------------------------------- pages
    @app.get("/")
    def index():
        return render_template("index.html", device_types=Device.available_types(),
                               sensor_types=Sensor.available_types(),
                               rules=service.controller.rules)

    @app.get("/events")
    def events():
        args = request.args
        results, error = [], None
        try:
            results = service.house.event_log.search(
                start=_parse_date(args.get("start")),
                end=_parse_date(args.get("end"), end_of_day=True),
                event_types=[EventType.parse(args["type"])] if args.get("type") else None,
                rooms=[args["room"]] if args.get("room") else None,
                text=args.get("text"),
                min_value=args.get("min"), max_value=args.get("max"))
        except SmartHomeError as exc:
            error = str(exc)
        return render_template("events.html", results=list(reversed(results))[:300],
                               total=len(results), error=error, args=args,
                               event_types=list(EventType))

    @app.get("/report")
    def report():
        log = service.house.event_log
        summaries = service.controller.reports.monthly_summary()
        bills = {bill.period: bill for bill in service.billing.monthly_bills(log)}
        running = log.running_energy()
        return render_template("report.html", summaries=summaries, bills=bills,
                               running=running[-1][1] if running else None,
                               total=log.total_energy(), tariff=service.billing.tariff,
                               by_room=service.controller.reports.energy_by_room())

    @app.get("/analytics")
    def analytics():
        return render_template("analytics.html", stats=service.analytics.summary(),
                               anomalies=service.detector.detect(service.house.event_log),
                               rules=service.detector.rules,
                               outbox=list(reversed(service.notifier.messages)),
                               sorted_devices=service.controller.sort_devices("power"))

    # -------------------------------------------------------------- actions
    @app.post("/rooms")
    @action
    def add_room():
        room = service.house.add_room(request.form.get("name", ""))
        return f"Room '{room.name}' added."

    @app.post("/devices")
    @action
    def add_device():
        room = service.house.get_room(request.form.get("room", ""))
        device = Device.create(request.form.get("type", ""), request.form.get("name", ""),
                               request.form.get("power"))
        room.add_device(device)
        return f"{device.device_type} '{device.name}' added to {room.name}."

    @app.post("/devices/<device_id>/toggle")
    @action
    def toggle_device(device_id):
        device = service.controller.find_device(device_id)
        device.toggle()
        return f"{device.name} is now {'ON' if device.is_on else 'OFF'}."

    @app.post("/devices/<device_id>/settings")
    @action
    def change_setting(device_id):
        device = service.controller.find_device(device_id)
        device.apply_setting(request.form.get("setting", ""), request.form.get("value", ""))
        return f"{device.name}: {device.status()}"

    @app.post("/sensors")
    @action
    def add_sensor():
        room = service.house.get_room(request.form.get("room", ""))
        sensor = Sensor.create(request.form.get("type", ""), request.form.get("name", ""))
        room.add_sensor(sensor)
        return f"{sensor.kind} '{sensor.name}' added to {room.name}."

    @app.post("/sensors/<sensor_id>/reading")
    @action
    def add_reading(sensor_id):
        sensor = service.controller.find_sensor(sensor_id)
        sensor.record(sensor.parse(request.form.get("value", "")))
        actions = service.controller.run_automation()
        return f"{sensor.name}: {sensor.value}{sensor.unit}" + (
            " | " + "; ".join(actions) if actions else "")

    @app.post("/simulate")
    @action
    def simulate():
        try:
            hours = int(request.form.get("hours", "0"))
        except ValueError:
            raise SmartHomeError("Hours must be a whole number.") from None
        energy = service.controller.simulate(hours)
        return f"Simulated {hours} h: {energy} used."

    @app.post("/reset")
    @action
    def reset():
        service.reset_demo()
        return "Demo data restored."

    return app


def _parse_date(text, end_of_day: bool = False):
    if not text:
        return None
    try:
        moment = datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise SmartHomeError(f"Date must look like 2026-12-01, got {text!r}.") from None
    return moment.replace(hour=23, minute=59, second=59) if end_of_day else moment


if __name__ == "__main__":
    create_app().run(debug=False)
