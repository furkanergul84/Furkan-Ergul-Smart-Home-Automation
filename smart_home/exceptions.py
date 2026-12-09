"""Custom exceptions of the Smart Home system.

All exceptions inherit from SmartHomeError, so a caller (for example the
web layer) can catch every domain error with a single `except SmartHomeError`
and show a clear message without crashing.
"""


class SmartHomeError(Exception):
    """Base class for all Smart Home errors."""


class InvalidValueError(SmartHomeError, ValueError):
    """Raised when a value is outside of its allowed range (e.g. brightness 150%)."""


class IncompatibleUnitError(SmartHomeError, TypeError):
    """Raised when two values with different units/types are combined
    (e.g. Energy + Money, or Money in TRY + Money in EUR)."""


class DeviceOffError(SmartHomeError):
    """Raised when an operation needs the device to be ON but it is OFF."""


class DeviceNotFoundError(SmartHomeError):
    """Raised when a device / sensor / room cannot be found."""


class DuplicateError(SmartHomeError):
    """Raised when the same device / sensor / room is added twice."""


class PersistenceError(SmartHomeError):
    """Raised when saved data cannot be read (corrupt / invalid file)."""
