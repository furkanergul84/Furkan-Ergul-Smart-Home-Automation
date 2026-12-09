"""Sending alerts to a pre-defined target (e-mail / WhatsApp / MMS).

Real sending needs accounts and API keys, so the project uses a
*simulated* channel: `OutboxNotifier` stores every message (with the
camera snapshot attached) in an outbox that the web UI shows. A real
`SmtpNotifier` could be added later by implementing the same `send()`
method - nothing else in the system would change.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime


class Notifier(ABC):
    """Contract of a notification channel."""

    @abstractmethod
    def send(self, target: str, subject: str, message: str,
             attachment: dict | None = None) -> dict:
        """Send one message and return what was sent."""


class OutboxNotifier(Notifier):
    """Simulated channel: keeps the messages in memory (an outbox)."""

    def __init__(self, channel: str = "e-mail") -> None:
        self._channel = channel
        self._outbox: list[dict] = []

    @property
    def messages(self) -> tuple[dict, ...]:
        return tuple(self._outbox)

    def send(self, target: str, subject: str, message: str,
             attachment: dict | None = None) -> dict:
        sent = {"channel": self._channel, "to": target, "subject": subject,
                "message": message, "attachment": attachment,
                "sent_at": datetime.now().replace(microsecond=0).isoformat()}
        self._outbox.append(sent)
        return sent
