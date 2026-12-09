"""Data persistence: save the whole house (with history) to a JSON file.

* Dates and decimals are stored as strings (ISO dates, Decimal text).
* Saving is atomic: data is written to a temporary file first and then
  renamed, so a crash while saving never leaves a half-written file.
* A missing file is normal (first start) -> `load()` returns None.
* A corrupt file is moved aside to `<name>.corrupt` and PersistenceError
  is raised, so the caller can decide what to do (e.g. start fresh).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from .exceptions import PersistenceError
from .house import House


class JsonRepository:
    """Stores one House in one JSON file."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def save(self, house: House) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temp = self._path.with_suffix(self._path.suffix + ".tmp")
        try:
            with temp.open("w", encoding="utf-8") as file:
                json.dump(house.to_dict(), file, ensure_ascii=False, indent=2)
            os.replace(temp, self._path)
        except OSError as error:
            raise PersistenceError(f"Could not save data to {self._path}: {error}") from error

    def load(self) -> House | None:
        try:
            with self._path.open(encoding="utf-8") as file:
                data = json.load(file)
        except FileNotFoundError:
            return None
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            self._quarantine()
            raise PersistenceError(f"Data file {self._path.name} is corrupt: {error}") from error
        if not isinstance(data, dict):
            self._quarantine()
            raise PersistenceError(f"Data file {self._path.name} has an unexpected format.")
        try:
            return House.from_dict(data)
        except PersistenceError:
            self._quarantine()
            raise

    def _quarantine(self) -> None:
        """Keep the broken file for inspection instead of overwriting it."""
        try:
            os.replace(self._path, self._path.with_suffix(self._path.suffix + ".corrupt"))
        except OSError:
            pass
