"""The app's log (written to the terminal): secrets taken out of everything written.

OpenAlex takes its key in the URL (`api_key=…`), and the HTTP library logs every
request's URL; an error's message and traceback can carry it too. The other services
take their keys in headers, which aren't logged. Whatever is written, a value after
`api_key=`, `key=`, `token=` and the like is replaced, so a log shared to report a
problem never shows the user's key."""

from __future__ import annotations

import logging
import re

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_SECRET = re.compile(
    r"(?i)\b(api[_-]?key|key|access[_-]?token|token|secret|password)=([^&\s\"'<>]+)"
)


def redact(text: str) -> str:
    """The text with each secret's value replaced by `…`."""
    return _SECRET.sub(lambda m: f"{m.group(1)}=…", text)


class RedactingFormatter(logging.Formatter):
    """Formats as usual, then takes the secrets out (the message, its arguments and a
    traceback alike)."""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def setup(level: str) -> None:
    """The root logger writing to the terminal, secrets taken out. The installed app has
    no terminal: it writes to logs/sciribe.log in Sciribe's folder (1 MB, 3 kept)."""
    logging.basicConfig(level=level, format=FORMAT)
    from sciribe.config.bundle import FROZEN

    if FROZEN:
        from logging.handlers import RotatingFileHandler

        from sciribe.config.paths import app_dir

        folder = app_dir() / "logs"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            handler = RotatingFileHandler(
                folder / "sciribe.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
            )
            logging.getLogger().addHandler(handler)
        except OSError:
            pass
    for handler in logging.getLogger().handlers:
        handler.setFormatter(RedactingFormatter(FORMAT))
