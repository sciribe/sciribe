"""Knowing when Sciribe is offline (PLAN.md §2.8). The window's own online/offline
signal says at once when there is no network at all; otherwise an outside server built
for this is asked (an empty answer; nothing about the user or the paper is sent, §2.7).
Asked only while something that needs the internet could be used."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

import httpx

log = logging.getLogger("sciribe.connection")

CHECK_URL = "https://cp.cloudflare.com/generate_204"
EVERY_ONLINE = 60  # seconds between checks while it answers
EVERY_OFFLINE = 15  # … and while it doesn't
IDLE = 15  # how often to look whether checking is needed


class ConnectionMonitor:
    def __init__(
        self,
        needed: Callable[[], bool],
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.needed = needed
        self.transport = transport
        self.checked: bool | None = None  # the outside check's answer; None: not asked
        self.window_offline = False  # a window says there is no network at all
        self.listeners: list[Callable[[], None]] = []
        self._wake = asyncio.Event()

    @property
    def offline(self) -> bool:
        return self.window_offline or self.checked is False

    def _update(self, **changes: bool | None) -> None:
        before = self.offline
        for name, value in changes.items():
            setattr(self, name, value)
        if self.offline != before:
            log.info("offline" if self.offline else "online again")
            for listener in list(self.listeners):
                try:
                    listener()
                except Exception:  # one window's failure must not stop the others
                    log.exception("connection listener failed")

    async def check(self) -> bool:
        """Ask the outside server; True if it answered."""
        try:
            async with httpx.AsyncClient(timeout=5.0, transport=self.transport) as client:
                response = await client.get(CHECK_URL)
            online = response.status_code in (200, 204)
        except httpx.HTTPError:
            online = False
        if online:  # an answer came, so there is a network whatever a window said
            self._update(checked=True, window_offline=False)
        else:
            self._update(checked=False)
        return online

    def window_signal(self, online: bool) -> None:
        """A window's online/offline event; checked again straight away."""
        self._update(window_offline=not online)
        self._wake.set()

    def request_failed(self) -> None:
        """A provider or a citation source couldn't be reached: check now."""
        self._wake.set()

    def check_now(self) -> None:
        """Check again straight away (a request failed, or what needs the internet
        changed with the settings)."""
        self._wake.set()

    async def run(self) -> None:
        """The checking loop, for the app's lifetime."""
        while True:
            if self.needed():
                await self.check()
                wait = EVERY_ONLINE if self.checked else EVERY_OFFLINE
            else:
                self._update(checked=None)  # not asked: only the window's signal counts
                wait = IDLE
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), wait)
            except TimeoutError:
                pass
