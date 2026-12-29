"""Finding, starting and stopping Ollama on this computer (PLAN.md §8.3).

Sciribe starts Ollama as `ollama serve` (the program inside the app on macOS and
Windows), so it owns that process and can stop it without a window or administrator
rights. It stops only what it started, or an Ollama installed while it was open, and
only when its last window closes, unless *Always leave Ollama running* is on. The
record of what it started is kept in state/session.json, so it survives a crash.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import signal
import subprocess
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from sciribe.config.bundle import hidden
from sciribe.config.paths import state_dir
from sciribe.core.ai.providers import OllamaProvider, ProviderError
from sciribe.core.text import tx
from sciribe.services.settings import SettingsService

log = logging.getLogger("sciribe.ollama")

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}  # noqa: S104 - names, not a bind
START_WAIT_SECONDS = 30


def _usual_places() -> list[Path]:
    """Where the installers put the program, if it is not on the system path."""
    home = Path.home()
    if sys.platform == "darwin":
        return [
            Path("/Applications/Ollama.app/Contents/Resources/ollama"),
            home / "Applications/Ollama.app/Contents/Resources/ollama",
            Path("/opt/homebrew/bin/ollama"),
            Path("/usr/local/bin/ollama"),
        ]
    if sys.platform.startswith("win"):
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        return [local / "Programs/Ollama/ollama.exe"]
    return [Path("/usr/local/bin/ollama"), Path("/usr/bin/ollama"), home / ".local/bin/ollama"]


def find_program() -> Path | None:
    found = shutil.which("ollama")
    if found:
        return Path(found)
    return next((p for p in _usual_places() if p.is_file()), None)


@dataclass(frozen=True)
class OllamaStatus:
    state: str  # "running", "stopped" (installed, not running), "missing", "remote"
    version: str = ""
    program: Path | None = None
    ours: bool = False  # Sciribe will stop it on exit
    message: str = ""  # why a remote Ollama can't be reached


class OllamaManager:
    def __init__(
        self,
        settings: SettingsService,
        *,
        state_file: Path | None = None,
        find: Callable[[], Path | None] = find_program,
        launch: Callable[[Path, str], int] | None = None,
        kill: Callable[[int], None] | None = None,
        probe: Callable[[str], Awaitable[str]] | None = None,
    ) -> None:
        self.settings = settings
        self.file = state_file or state_dir() / "session.json"
        self._find = find
        self._launch = launch or self._spawn
        self._kill = kill or self._terminate
        self._probe = probe or (lambda host: OllamaProvider(host=host).version(host))
        self._starting: asyncio.Task | None = None
        self.missing_at_launch = False
        self.notice = ""  # told to the user by the first window that opens

    # ------------------------------------------------------------ the record
    def _record(self) -> dict:
        try:
            data = json.loads(self.file.read_text("utf-8"))
        except (OSError, ValueError):
            return {}
        return data.get("ollama", {}) if isinstance(data, dict) else {}

    def _save(self, record: dict) -> None:
        try:
            data = json.loads(self.file.read_text("utf-8"))
            data = data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            data = {}
        if record:
            data["ollama"] = record
        else:
            data.pop("ollama", None)
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps(data, indent=2), "utf-8")

    # ------------------------------------------------------------ state
    @property
    def host(self) -> str:
        return self.settings.get("ollama").host

    def is_local(self, host: str | None = None) -> bool:
        return (urlparse(host or self.host).hostname or "") in LOCAL_HOSTS

    async def status(self) -> OllamaStatus:
        program = self._find()
        try:
            version = await self._probe(self.host)
        except ProviderError as exc:
            if not self.is_local():
                return OllamaStatus("remote", program=program, message=str(exc))
            if program is None:
                return OllamaStatus("missing")
            self._noticed_install()
            return OllamaStatus("stopped", program=program)
        if program is not None:
            self._noticed_install()
        return OllamaStatus("running", version, program, ours=self.is_ours())

    def is_ours(self) -> bool:
        record = self._record()
        return bool(record.get("pid") or record.get("installed_here"))

    def _noticed_install(self) -> None:
        """Ollama was missing when Sciribe opened and is there now: the user installed it
        through the guide, so Sciribe stops it on exit, whoever started it."""
        if self.missing_at_launch and not self._record().get("installed_here"):
            self._save({**self._record(), "installed_here": True})

    # ------------------------------------------------------------ starting
    async def on_launch(self) -> None:
        """When Sciribe opens: keep a record from a crash if that Ollama still runs, note a
        missing Ollama, and start it if it is the chosen provider and may be started."""
        status = await self.status()
        if self._record() and status.state != "running":
            self._save({})  # what we started is gone
        self.missing_at_launch = status.state == "missing"
        ai, ollama = self.settings.get("ai"), self.settings.get("ollama")
        if ai.provider == "ollama" and ollama.auto_start and status.state == "stopped":
            await self.start(announce=True)

    async def ensure_running(self) -> bool:
        """Start Ollama for an AI action if it is installed here, not running, and may be
        started. True if it is running afterwards."""
        if not (self.is_local() and self.settings.get("ollama").auto_start):
            return False
        return (await self.status()).state == "running" or await self.start()

    async def start(self, *, announce: bool = False) -> bool:
        """Start `ollama serve` and wait until it answers; one start at a time.
        `announce`: tell the first window that opens."""
        if self._starting is None or self._starting.done():
            self._starting = asyncio.create_task(self._start(announce))
        return await asyncio.shield(self._starting)

    async def _start(self, announce: bool) -> bool:
        program = self._find()
        if program is None or not self.is_local():
            return False
        try:
            pid = self._launch(program, self.host)
        except OSError as exc:
            log.warning("could not start Ollama: %s", exc)
            return False
        self._save({**self._record(), "pid": pid, "host": self.host})
        if announce:
            self.notice = tx("ollama.sciribe_is_starting_ollama_it")
        for _ in range(START_WAIT_SECONDS * 4):
            await asyncio.sleep(0.25)
            try:
                await self._probe(self.host)
                log.info("started Ollama (pid %s)", pid)
                return True
            except ProviderError:
                continue
        log.warning("Ollama did not answer within %s s", START_WAIT_SECONDS)
        return False

    def _spawn(self, program: Path, host: str) -> int:
        address = urlparse(host).netloc or "127.0.0.1:11434"
        env = {**os.environ, "OLLAMA_HOST": address}
        state_dir().mkdir(parents=True, exist_ok=True)
        out = (state_dir() / "ollama.log").open("ab")
        flags: dict = {}
        if sys.platform.startswith("win"):
            flags["creationflags"] = (
                subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
            )
        else:
            flags["start_new_session"] = True
        process = subprocess.Popen(  # noqa: S603 - the Ollama program, found above
            [str(program), "serve"],
            env=env,
            stdout=out,
            stderr=out,
            stdin=subprocess.DEVNULL,
            **flags,
        )
        return process.pid

    # ------------------------------------------------------------ stopping
    def stop_if_ours(self) -> bool:
        """When the last window closes. True if Ollama was stopped."""
        record = self._record()
        if not record:
            return False
        self._save({})
        if self.settings.get("ollama").leave_running:
            return False
        stopped = False
        if record.get("pid"):
            self._kill(int(record["pid"]))
            stopped = True
        elif record.get("installed_here"):
            stopped = self._stop_installed()
        if stopped:
            log.info("Sciribe stopped Ollama.")
        return stopped

    @staticmethod
    def _terminate(pid: int) -> None:
        try:
            if sys.platform.startswith("win"):
                subprocess.run(  # noqa: S603, S607 - fixed program
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    capture_output=True,
                    check=False,
                    **hidden(),
                )
            else:
                os.killpg(pid, signal.SIGTERM)  # the server and the models it runs
        except (ProcessLookupError, PermissionError, OSError):
            pass

    @staticmethod
    def _stop_installed() -> bool:
        """Ollama the user started after installing it during this session: quit the app
        (macOS, Windows). On Linux it may be a system service, which needs
        administrator rights, so it is left running."""
        if sys.platform == "darwin":
            args = ["osascript", "-e", 'quit app "Ollama"']
        elif sys.platform.startswith("win"):
            args = ["taskkill", "/IM", "ollama app.exe", "/IM", "ollama.exe", "/F"]
        else:
            return False
        result = subprocess.run(args, capture_output=True, check=False, **hidden())  # noqa: S603
        return result.returncode == 0
