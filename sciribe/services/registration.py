"""Optional registration (PLAN.md P5; state/registration.json). Sent to sciribe.org
only when the user registers; Sciribe works the same without it."""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

import httpx

from sciribe.config.paths import state_dir
from sciribe.core.citations.lookup import USER_AGENT
from sciribe.core.text import tx

API = os.environ.get("SCIRIBE_API", "https://sciribe.org/api")
FIELDS = ("email", "name", "field", "country")


class Unreachable(Exception):
    """sciribe.org didn't answer, or refused."""


class Registration:
    def __init__(self, file: Path | None = None, api: str = API) -> None:
        self.file = file or state_dir() / "registration.json"
        self.api = api

    def _load(self) -> dict:
        try:
            data = json.loads(self.file.read_text("utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, data: dict) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.file.with_suffix(".tmp")
        temp.write_text(json.dumps({**data, "version": 1}, indent=1), "utf-8")
        os.replace(temp, self.file)

    def details(self) -> dict:
        """What was registered: e-mail, name, field, country, news ({} if not)."""
        data = self._load()
        if not data.get("email"):
            return {}
        return {key: data.get(key, "") for key in FIELDS} | {"news": bool(data.get("news"))}

    @property
    def registered(self) -> bool:
        data = self._load()
        return bool(data.get("email")) and not data.get("pending")

    @property
    def pending(self) -> str:
        """The address this computer asked to join, until its owner confirms by the
        e-mailed link ("" if none)."""
        data = self._load()
        return str(data.get("email", "")) if data.get("pending") else ""

    def ask_due(self) -> bool:
        """Asked once, after the first export, unless registered."""
        data = self._load()
        return not data.get("email") and not data.get("asked")

    def asked(self) -> None:
        data = self._load()
        data["asked"] = True
        self._save(data)

    async def register(self, details: dict) -> tuple[str, bool]:
        """Send to sciribe.org. A new address is registered at once (its e-mail has a
        link to remove it). An address already registered from another computer
        waits: nothing changes until its owner opens the e-mailed link ("pending"), and
        a second ask within the hour sends no e-mail ("wait"). This computer's key
        marks its own changes. Returns the outcome ("registered", "pending" or "wait")
        and whether news e-mails wait for the address to confirm them. Raises
        ValueError for an e-mail address it refuses, Unreachable otherwise."""
        sent = {key: str(details.get(key, "")).strip() for key in FIELDS}
        sent["news"] = bool(details.get("news"))
        data = self._load()
        mine = data.get("key", "") if data.get("email") == sent["email"] else ""
        answer = await self._post("register", sent | {"key": mine})
        news = answer.get("news") == "confirm"
        data = self._load()
        if answer.get("wait"):
            # A link went out less than an hour ago: an earlier ask here stays as it was.
            return ("pending" if self.pending == sent["email"] else "wait"), news
        data.update(sent, registered=date.today().isoformat(), asked=True)
        data["key"] = str(answer.get("key", ""))
        data["pending"] = bool(answer.get("pending"))
        self._save(data)
        return ("pending" if data["pending"] else "registered"), news

    async def check(self) -> None:
        """Forgets the registration here if it was removed (the e-mail's link). Its
        key lets only this copy ask. Unreachable: what is known here stays."""
        data = self._load()
        if not data.get("email"):
            return
        if data.get("key"):
            try:
                answer = await self._post("status", {"email": data["email"], "key": data["key"]})
            except (Unreachable, ValueError):
                return
            if answer.get("registered") is not False:
                if data.get("pending"):  # the owner opened the link: this computer is in
                    data["pending"] = False
                    self._save(data)
                return
            if data.get("pending") and answer.get("pending"):
                return  # still waiting for the link
        self._forget()  # removed, the link expired, or registered before keys

    async def remove(self) -> bool:
        """Removed at once with this computer's key (True; sciribe.org e-mails that
        it is done); without a key it e-mails a removal link. Forgotten here. A pending
        ask is only forgotten here: the address's registration stays as it is."""
        data = self._load()
        answer = {}
        if data.get("email") and not data.get("pending"):
            answer = await self._post(
                "remove", {"email": data["email"], "key": data.get("key", "")}
            )
        self._forget()
        return bool(answer.get("removed"))

    def _forget(self) -> None:
        data = self._load()
        for key in (*FIELDS, "news", "registered", "key", "pending"):
            data.pop(key, None)
        self._save(data)

    async def _post(self, path: str, body: dict) -> dict:
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                reply = await client.post(
                    f"{self.api}/{path}", json=body, headers={"User-Agent": USER_AGENT}
                )
        except httpx.HTTPError as exc:
            raise Unreachable(str(exc)) from exc
        try:
            answer = reply.json()
        except ValueError:
            answer = {}
        if reply.status_code == 400 and answer.get("error") == "e-mail":
            raise ValueError(tx("register.check_the_e_mail_address"))
        if reply.status_code != 200:
            raise Unreachable(f"{reply.status_code}")
        return answer
