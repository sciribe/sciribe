"""One document per window (PLAN.md §2.1): the server's record of windows."""

from __future__ import annotations

from pathlib import Path

from sciribe.core.document.model import Block, Document, Span
from sciribe.services.document import DocumentService
from sciribe.services.preview import PreviewService
from sciribe.ui.shell.windows import POPOUT, Session, Windows


def make_windows(tmp_path: Path) -> Windows:
    def make(wid: str) -> Session:
        return Session(wid, DocumentService(), PreviewService(build_root=tmp_path / wid))

    return Windows(make, native=False, port=0)


def paper(text: str) -> Document:
    return Document(blocks=[Block(type="paragraph", spans=[Span(text)])])


def test_each_window_has_its_own_document(tmp_path):
    windows = make_windows(tmp_path)
    one, two = windows.new_session(), windows.new_session(paper("Second"))
    assert one.id != two.id
    assert one.docs is not two.docs and one.preview is not two.preview
    assert two.docs.title == "Second"
    assert set(windows.sessions) == {one.id, two.id}


def test_find_the_window_showing_a_file(tmp_path):
    windows = make_windows(tmp_path)
    session = windows.new_session(paper("Saved"))
    path = session.docs.save(tmp_path / "saved")
    windows.new_session()
    assert windows.find(path) is None  # a browser tab that was closed
    session.page = object()  # type: ignore[assignment]  # its tab shows it
    assert windows.find(path) is session
    assert windows.find(tmp_path / "other.sciribe") is None


def test_closed_window_is_forgotten_and_its_preview_removed(tmp_path):
    windows = make_windows(tmp_path)
    session = windows.new_session()
    session.preview.root.mkdir(parents=True, exist_ok=True)
    windows._event({"event": "closed", "id": session.id + POPOUT})  # only its pop-out
    assert session.id in windows.sessions
    windows._event({"event": "closed", "id": session.id})
    assert session.id not in windows.sessions
    assert not session.preview.root.exists()


def test_untouched_means_new_and_empty(tmp_path):
    docs = DocumentService()
    assert docs.is_untouched
    docs.document = paper("Some text")
    assert not docs.is_untouched
    docs.replace(paper("Sample"))  # not edited, but has text: keeps its window
    assert not docs.is_untouched
    docs.replace(Document())
    docs.save(tmp_path / "empty")
    assert not docs.is_untouched  # saved, so it is a document of its own
