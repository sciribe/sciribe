"""A small event bus (PLAN.md §11.1): modules tell each other what changed
without importing each other. Topics in use:

    settings.changed   file: str, path: tuple   (a setting was changed in Settings)
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

Handler = Callable[..., Any]


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = defaultdict(list)

    def subscribe(self, topic: str, handler: Handler) -> Callable[[], None]:
        """Call `handler(**payload)` on each `publish(topic, ...)`; returns an unsubscribe."""
        self._handlers[topic].append(handler)
        return lambda: self._handlers[topic].remove(handler)

    def publish(self, topic: str, **payload: Any) -> None:
        for handler in list(self._handlers[topic]):
            try:
                handler(**payload)
            except Exception:  # one faulty listener must not stop the others
                log.exception("Handler for %s failed", topic)
