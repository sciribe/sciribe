"""AI history (PLAN.md §2.4): every action recorded, its status, and saving it."""

from pathlib import Path

from sciribe.core.ai.providers import Usage
from sciribe.core.document.model import Document
from sciribe.core.fileformat.sciribe_file import content_key, read, write
from sciribe.services.history import AIHistory


def test_actions_are_recorded_with_their_outcome():
    history = AIHistory()
    entry = history.start("elaborate", "Elaborate", "Ollama", "qwen3:8b", "word " * 50)
    assert entry.outcome == "running" and entry.excerpt.endswith("…") and len(entry.excerpt) <= 80
    history.finish(entry, "applied", change_ids=["c1"], usage=Usage(10, 5), seconds=2.5)
    assert (
        entry.outcome == "applied" and entry.change_ids == ["c1"] and entry.usage.output_tokens == 5
    )
    other = history.start("elaborate", "Elaborate", "Ollama", "qwen3:8b", "short")
    history.finish(other, "failed", message="Ollama is not running.")
    assert [e.outcome for e in history.entries] == ["applied", "failed"]
    assert other.id != entry.id and other.excerpt == "short"


def test_the_status_follows_the_paper():
    history = AIHistory()
    entry = history.start("refine", "Refine", "Ollama", "m", "text")
    history.finish(entry, "applied", change_ids=["c1", "c2"])
    history.refresh({"c1", "c2"}, set())
    status = history.status(entry)
    assert (status.label, status.can_show, status.can_reject) == ("Pending", True, True)
    history.decide({"c1": "accepted"})
    history.refresh({"c2"}, set())
    assert history.status(entry).label == "Partly decided" and history.status(entry).can_reject
    history.decide({"c2": "rejected"})
    history.refresh(set(), set())
    status = history.status(entry)
    assert (status.label, status.can_reject) == ("Partly accepted", False)
    gone = history.start("refine", "Refine", "Ollama", "m", "text")
    history.finish(gone, "applied", change_ids=["c3"])
    assert history.status(gone).label == "Removed"
    answer = history.start("explain", "Explain", "Ollama", "m", "text")
    history.finish(answer, "shown")
    answer.comment_id = "k1"
    assert history.status(answer).label == "Answered"
    history.refresh(set(), {"k1"})
    assert history.status(answer).label == "Added as comment"


def test_the_history_is_saved_with_the_paper_unless_switched_off(tmp_path: Path):
    history = AIHistory()
    entry = history.start("ask", "Ask", "Ollama", "m", "", author="Ada", request="Why?")
    history.finish(entry, "applied", change_ids=["c1"], decisions={"c1": "accepted"})
    document = Document(ai_history=history.to_json())
    path = tmp_path / "h.sciribe"
    write(document, path)
    opened = read(path).document
    assert opened.save_history is True
    again = AIHistory()
    again.load(opened.ai_history)
    row = again.entries[0]
    assert (row.author, row.request, row.decisions) == ("Ada", "Why?", {"c1": "accepted"})
    document.save_history = False
    write(document, path)
    opened = read(path).document
    assert opened.save_history is False and opened.ai_history == []
    assert content_key(Document(save_history=False)) != content_key(Document())
