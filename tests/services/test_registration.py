import asyncio
from pathlib import Path

import pytest

from sciribe.services.registration import Registration


class Fake(Registration):
    def __init__(self, file: Path) -> None:
        super().__init__(file, api="http://unused")
        self.sent: list[tuple[str, dict]] = []
        self.on_server = True

    async def _post(self, path: str, body: dict) -> dict:
        self.sent.append((path, body))
        if path == "status":
            return {"ok": True, "registered": self.on_server}
        if path == "register":
            return {"ok": True, "key": "k1"}
        return {"ok": True, "removed": body.get("key") == "k1"}


def test_register_then_remove(tmp_path: Path) -> None:
    reg = Fake(tmp_path / "r.json")
    assert reg.ask_due() and not reg.registered
    details = {"email": " a@b.org ", "name": "Ada", "field": "", "country": "Norway", "news": 1}
    asyncio.run(reg.register(details))
    assert reg.sent[0] == (
        "register",
        {
            "email": "a@b.org",
            "name": "Ada",
            "field": "",
            "country": "Norway",
            "news": True,
            "key": "",
        },
    )
    assert reg.registered and not reg.ask_due()
    assert reg.details()["email"] == "a@b.org"
    assert asyncio.run(reg.remove()) is True  # removed at once with the key
    assert reg.sent[1] == ("remove", {"email": "a@b.org", "key": "k1"})
    assert not reg.registered and not reg.ask_due()  # asked once, not again


def test_changes_carry_this_computers_key(tmp_path: Path) -> None:
    reg = Fake(tmp_path / "r.json")
    asyncio.run(reg.register({"email": "a@b.org"}))
    assert reg.sent[0][1]["key"] == ""  # new here: sciribe.org decides (new or another computer)
    asyncio.run(reg.register({"email": "a@b.org", "news": True}))
    assert reg.sent[1][1]["key"] == "k1"  # a change from this computer
    asyncio.run(reg.register({"email": "c@d.org"}))
    assert reg.sent[2][1]["key"] == ""  # another address: not this key


def test_removed_by_the_email_link(tmp_path: Path) -> None:
    reg = Fake(tmp_path / "r.json")
    asyncio.run(reg.register({"email": "a@b.org"}))
    asyncio.run(reg.check())
    assert reg.sent[-1] == ("status", {"email": "a@b.org", "key": "k1"})
    assert reg.registered  # still on sciribe.org
    reg.on_server = False  # "Didn't register? Remove it" clicked
    asyncio.run(reg.check())
    assert not reg.registered and not reg.ask_due()


def test_check_offline_keeps_it(tmp_path: Path) -> None:
    reg = Registration(tmp_path / "r.json", api="http://127.0.0.1:9")
    reg._save({"email": "a@b.org", "key": "k1"})
    asyncio.run(reg.check())
    assert reg.registered


def test_asked_once(tmp_path: Path) -> None:
    reg = Fake(tmp_path / "r.json")
    reg.asked()
    assert not reg.ask_due()


def test_unreachable(tmp_path: Path) -> None:
    from sciribe.services.registration import Unreachable

    reg = Registration(tmp_path / "r.json", api="http://127.0.0.1:9")
    with pytest.raises(Unreachable):
        asyncio.run(reg.register({"email": "a@b.org"}))
    assert not reg.registered


class Joining(Fake):
    """An address already registered elsewhere: sciribe.org asks its owner first."""

    def __init__(self, file: Path) -> None:
        super().__init__(file)
        self.state = "pending"  # pending | registered | gone
        self.wait = False

    async def _post(self, path: str, body: dict) -> dict:
        self.sent.append((path, body))
        if path == "register":
            if self.wait:
                return {"ok": True, "pending": True, "wait": True}
            return {"ok": True, "pending": True, "key": "p1"}
        if path == "status":
            return {
                "ok": True,
                "registered": self.state == "registered",
                "pending": self.state == "pending",
            }
        return {"ok": True}


def test_another_computers_address_waits_for_its_owner(tmp_path: Path) -> None:
    reg = Joining(tmp_path / "r.json")
    outcome, _ = asyncio.run(reg.register({"email": "a@b.org", "name": "Ada"}))
    assert outcome == "pending" and reg.pending == "a@b.org" and not reg.registered
    asyncio.run(reg.check())
    assert reg.pending  # still waiting
    reg.state = "registered"  # the owner opened the link
    asyncio.run(reg.check())
    assert reg.registered and not reg.pending


def test_a_pending_ask_expires_or_is_cancelled_here_only(tmp_path: Path) -> None:
    reg = Joining(tmp_path / "r.json")
    asyncio.run(reg.register({"email": "a@b.org"}))
    reg.state = "gone"  # the link expired
    asyncio.run(reg.check())
    assert not reg.pending and not reg.registered
    asyncio.run(reg.register({"email": "a@b.org"}))
    sent = len(reg.sent)
    asyncio.run(reg.remove())  # Cancel request: nothing sent, the owner's registration stays
    assert len(reg.sent) == sent and not reg.pending


def test_a_second_ask_within_the_hour_sends_nothing_new(tmp_path: Path) -> None:
    reg = Joining(tmp_path / "r.json")
    reg.wait = True
    outcome, _ = asyncio.run(reg.register({"email": "a@b.org"}))
    assert outcome == "wait" and not reg.pending  # nothing to wait for here
    reg.wait = False
    asyncio.run(reg.register({"email": "a@b.org"}))
    reg.wait = True
    outcome, _ = asyncio.run(reg.register({"email": "a@b.org"}))
    assert outcome == "pending"  # the earlier ask from here still stands
