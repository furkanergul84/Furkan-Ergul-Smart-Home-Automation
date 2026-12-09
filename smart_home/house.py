"""The house is the top level container of the model."""

from __future__ import annotations

from datetime import datetime

from .clock import SimulatedClock
from .devices import Device
from .events import EventLog
from .exceptions import DeviceNotFoundError, DuplicateError, InvalidValueError, PersistenceError
from .room import Room
from .sensors import Sensor


class House:
    """A house made of rooms, with one shared history (EventLog).

    Relationship: *composition* - the house itself creates its rooms
    (`add_room` takes a name, not a Room object) and its event log.
    A room cannot exist without its house.
    """

    def __init__(self, name: str, clock=None) -> None:
        if not isinstance(name, str) or not name.strip():
            raise InvalidValueError("House name cannot be empty.")
        self._name = name.strip()
        self._rooms: dict[str, Room] = {}
        # The whole system runs on simulated time so that hours can be fast-forwarded.
        self._event_log = EventLog(clock or SimulatedClock())

    @property
    def name(self) -> str:
        return self._name

    @property
    def event_log(self) -> EventLog:
        return self._event_log

    @property
    def clock(self):
        return self._event_log.clock

    def add_room(self, room_name: str) -> Room:
        """Create a new room inside the house and return it."""
        if not isinstance(room_name, str) or not room_name.strip():
            raise InvalidValueError("Room name cannot be empty.")
        key = room_name.strip().lower()
        if key in self._rooms:
            raise DuplicateError(f"Room '{room_name}' already exists.")
        room = Room(room_name, self._event_log)
        self._rooms[key] = room
        return room

    def remove_room(self, room_name: str) -> None:
        room = self._rooms.get(room_name.strip().lower())
        if room is None:
            raise DeviceNotFoundError(f"No room called '{room_name}'.")
        if len(room) or room.sensors:
            raise InvalidValueError(f"Room '{room.name}' is not empty.")
        del self._rooms[room_name.strip().lower()]

    def get_room(self, room_name: str) -> Room:
        try:
            return self._rooms[room_name.strip().lower()]
        except (KeyError, AttributeError):
            raise DeviceNotFoundError(f"No room called '{room_name}'.") from None

    @property
    def rooms(self) -> tuple[Room, ...]:
        return tuple(self._rooms.values())

    @property
    def all_devices(self) -> list[Device]:
        return [device for room in self._rooms.values() for device in room.devices]

    @property
    def all_sensors(self) -> list[Sensor]:
        return [sensor for room in self._rooms.values() for sensor in room.sensors]

    def find_room_of(self, device: Device) -> Room:
        """Return the room in which `device` is placed."""
        for room in self._rooms.values():
            if device in room:
                return room
        raise DeviceNotFoundError(f"'{device.name}' is not in any room.")

    @property
    def current_power(self) -> float:
        return sum(room.current_power for room in self._rooms.values())

    # ---- persistence -----------------------------------------------------
    def to_dict(self) -> dict:
        """Everything needed to rebuild the house: rooms, devices, sensors, history, clock."""
        return {
            "format_version": 1,
            "name": self._name,
            "clock": self.clock.now().isoformat(),
            "rooms": [room.to_dict() for room in self._rooms.values()],
            "events": self._event_log.to_list(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> House:
        """Rebuild a house from `to_dict()` output. Raises PersistenceError on bad data."""
        try:
            house = cls(data["name"], SimulatedClock(datetime.fromisoformat(data["clock"])))
            for room_data in data["rooms"]:
                room = house.add_room(room_data["name"])
                for device_data in room_data.get("devices", []):
                    room.add_device(Device.from_dict(device_data))
                for sensor_data in room_data.get("sensors", []):
                    room.add_sensor(Sensor.from_dict(sensor_data))
            house._event_log.load_list(data.get("events", []))
        except PersistenceError:
            raise
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            # InvalidValueError is a ValueError, so invalid saved values land here too
            raise PersistenceError(f"Saved house data is invalid: {error}") from error
        return house

    def __len__(self) -> int:
        return len(self._rooms)

    def __iter__(self):
        return iter(tuple(self._rooms.values()))

    def __str__(self) -> str:
        return f"House '{self._name}' ({len(self._rooms)} rooms, {self.current_power:.1f} W)"

    def __repr__(self) -> str:
        return f"House(name={self._name!r})"
