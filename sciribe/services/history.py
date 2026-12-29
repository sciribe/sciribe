"""AI history (PLAN.md §2.4): every AI action on this paper, so each can be found again
and its pending changes rejected. Shown in the History tab; saved with the paper unless
the user switches that off (the answers' text is never saved, only the row)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from sciribe.core.ai.providers import Usage
from sciribe.core.document.model import new_id
from sciribe.core.text import tx
from sciribe.services.statistics import STATS, feature_key

Outcome = Literal[
    "running", "applied", "unchanged", "shown", "cancelled", "failed", "lost", "refused"
]
Decision = Literal["accepted", "rejected"]
EXCERPT = 80  # characters of the selection kept to recognise the action by


@dataclass
class HistoryEntry:
    action: str  # the action's key
    name: str  # as the user knows it, "Elaborate"
    provider: str
    model: str
    excerpt: str  # the start of the selection
    author: str = ""  # who ran it (Your name)
    request: str = ""  # Ask's request
    started: datetime = field(default_factory=datetime.now)
    id: str = field(default_factory=lambda: new_id("h"))
    outcome: Outcome = "running"
    message: str = ""  # why it failed
    change_ids: list[str] = field(default_factory=list)  # its tracked changes
    # What became of each change once decided (a change no longer in the paper and
    # not decided was deleted or replaced).
    decisions: dict[str, Decision] = field(default_factory=dict)
    passage: str = ""  # an answer's passage in the Word view, this session only
    comment_id: str = ""  # the comment an answer became (Add as comment)
    usage: Usage = Usage()
    seconds: float = 0.0

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "action": self.action,
            "name": self.name,
            "author": self.author,
            "provider": self.provider,
            "model": self.model,
            "excerpt": self.excerpt,
            "request": self.request,
            "started": self.started.isoformat(timespec="seconds"),
            "outcome": self.outcome,
            "message": self.message,
            "change_ids": list(self.change_ids),
            "decisions": dict(self.decisions),
            "comment_id": self.comment_id,
            "seconds": round(self.seconds, 1),
        }

    @classmethod
    def from_json(cls, data: dict) -> HistoryEntry | None:
        try:
            started = datetime.fromisoformat(str(data["started"]))
            outcome = data.get("outcome", "applied")
            entry = cls(
                action=str(data["action"]),
                name=str(data.get("name") or data["action"]),
                provider=str(data.get("provider", "")),
                model=str(data.get("model", "")),
                excerpt=str(data.get("excerpt", "")),
                author=str(data.get("author", "")),
                request=str(data.get("request", "")),
                started=started,
                id=str(data.get("id") or new_id("h")),
                # A row saved while its action ran: it never finished.
                outcome="cancelled" if outcome == "running" else outcome,
                message=str(data.get("message", "")),
                change_ids=[str(c) for c in data.get("change_ids") or []],
                decisions={
                    str(k): v
                    for k, v in (data.get("decisions") or {}).items()
                    if v in ("accepted", "rejected")
                },
                comment_id=str(data.get("comment_id", "")),
                seconds=float(data.get("seconds") or 0),
            )
        except (KeyError, TypeError, ValueError):
            return None
        return entry


@dataclass(frozen=True)
class Status:
    label: str
    kind: str  # for the badge's colour: pending, done, answer, quiet, error
    title: str = ""  # shown on hover
    can_show: bool = False
    can_reject: bool = False


class AIHistory:
    def __init__(self) -> None:
        self.entries: list[HistoryEntry] = []
        self.pending: set[str] = set()  # the paper's pending change ids
        self.comments: set[str] = set()  # the paper's comments
        self.open_answers: set[str] = set()  # passages whose answer card is open
        self.on_change: Callable[[], object] | None = None  # rows or their status changed

    def changed(self) -> None:
        if self.on_change:
            self.on_change()

    def start(
        self,
        action: str,
        name: str,
        provider: str,
        model: str,
        selection: str,
        *,
        author: str = "",
        request: str = "",
    ) -> HistoryEntry:
        text = " ".join(selection.split())
        excerpt = text if len(text) <= EXCERPT else text[: EXCERPT - 1].rstrip() + "…"
        entry = HistoryEntry(action, name, provider, model, excerpt, author, request)
        STATS.count(feature_key("ai", action))  # anonymous, opt-in (P5c)
        self.entries.append(entry)
        self.changed()
        return entry

    def finish(self, entry: HistoryEntry, outcome: Outcome, **details) -> None:
        entry.outcome = outcome
        for key, value in details.items():
            setattr(entry, key, value)
        self.changed()

    # ------------------------------------------------------------ saving
    def load(self, rows: list[dict]) -> None:
        """The history saved with a paper (replaces this window's)."""
        self.entries = [e for e in (HistoryEntry.from_json(r) for r in rows or []) if e]
        self.open_answers.clear()
        self.changed()

    def to_json(self) -> list[dict]:
        return [e.to_json() for e in self.entries]

    # ------------------------------------------------------------ status
    def refresh(self, pending: set[str], comments: set[str]) -> None:
        """The paper as it is now: its pending changes and comments."""
        if pending == self.pending and comments == self.comments:
            return
        self.pending = set(pending)
        self.comments = set(comments)
        self.changed()

    def decide(self, decided: dict[str, str]) -> None:
        """Changes just accepted or rejected in the Word view."""
        for change_id, decision in (decided or {}).items():
            if decision not in ("accepted", "rejected"):
                continue
            for entry in self.entries:
                if change_id in entry.change_ids:
                    entry.decisions[change_id] = decision  # type: ignore[assignment]
        self.changed()

    def status(self, entry: HistoryEntry) -> Status:
        match entry.outcome:
            case "running":
                return Status("Working…", "quiet")
            case "unchanged":
                return Status(
                    tx("history.no_changes"), "quiet", tx("history.the_model_suggested_no_changes")
                )
            case "cancelled":
                return Status("Stopped", "quiet")
            case "failed":
                return Status("Failed", "error", entry.message)
            case "refused":
                return Status("Refused", "error", entry.message)
            case "lost":
                return Status(
                    tx("history.text_gone"), "quiet", tx("history.the_text_was_deleted_while")
                )
            case "shown":
                if entry.comment_id and entry.comment_id in self.comments:
                    return Status(tx("history.added_as_comment"), "answer", can_show=True)
                return Status("Answered", "answer", can_show=entry.passage in self.open_answers)
        return self._applied(entry)

    def _applied(self, entry: HistoryEntry) -> Status:
        pending = [c for c in entry.change_ids if c in self.pending]
        decided = [
            entry.decisions[c]
            for c in entry.change_ids
            if c not in self.pending and c in entry.decisions
        ]
        if pending:
            label = "Partly decided" if decided else "Pending"
            return Status(label, "pending", can_show=True, can_reject=True)
        if decided and all(d == "accepted" for d in decided):
            return Status("Accepted", "done")
        if decided and all(d == "rejected" for d in decided):
            return Status("Rejected", "quiet")
        if decided:
            return Status("Partly accepted", "done")
        return Status(tx("history.removed"), "quiet", tx("history.its_change_was_deleted_or"))
