from pathlib import Path

import pytest

from sciribe.config.store import SettingsStore
from sciribe.core.document.model import Block, Span
from sciribe.core.events import EventBus
from sciribe.core.fileformat import sciribe_file
from sciribe.services.document import DocumentService, SaveCheckFailed
from sciribe.services.last_save import LastSave
from sciribe.services.recent import RecentFiles
from sciribe.services.recovery import Recovery
from sciribe.services.settings import SettingsService


def docs(tmp_path: Path) -> DocumentService:
    store = SettingsStore(tmp_path / "config", environ={})
    return DocumentService(settings=SettingsService(EventBus(), store))


def test_save_open_and_edited_state(tmp_path: Path) -> None:
    service = docs(tmp_path)
    assert not service.is_edited and service.name == "Untitled"
    service.document.blocks = [Block("paragraph", [Span("My paper: a study")])]
    assert service.is_edited
    path = service.save(tmp_path / "out" / "My paper")  # the extension is added
    assert path.name == "My paper.sciribe" and service.name == "My paper"
    assert not service.is_edited
    created = service.created

    other = docs(tmp_path)
    other.open(path)
    assert other.document == service.document and not other.is_edited
    other.document.blocks[0] = Block("paragraph", [Span("changed")], id="x")
    assert other.is_edited
    other.save()
    assert other.created == created  # kept on later saves


def test_suggested_path(tmp_path: Path) -> None:
    service = docs(tmp_path)
    service.document.blocks = [Block("paragraph", [Span("Deep nets / why?")])]
    assert service.suggested_path(tmp_path).name == "Deep nets why.sciribe"
    assert service.suggested_path(None).parent.name == "Sciribe"  # Documents/Sciribe
    service.settings.set("app", ("saving", "folder"), str(tmp_path / "papers"))
    assert service.suggested_path(tmp_path).parent == tmp_path / "papers"


def test_recent_files(tmp_path: Path) -> None:
    recent = RecentFiles(tmp_path / "recent.json")
    assert recent.list() == [] and recent.last_folder is None
    a, b = tmp_path / "a.sciribe", tmp_path / "b.sciribe"
    a.write_text("x")
    b.write_text("x")
    recent.add(a, "A")
    recent.add(b, "B")
    recent.add(a, "A again")
    assert [(r.path.name, r.title) for r in recent.list()] == [
        ("a.sciribe", "A again"),
        ("b.sciribe", "B"),
    ]
    b.unlink()
    assert [r.path.name for r in recent.list()] == ["a.sciribe"]
    assert recent.last_folder == tmp_path


def test_recovery(tmp_path: Path) -> None:
    recovery = Recovery(tmp_path / "recovery")
    service = docs(tmp_path)
    service.document.blocks = [Block("paragraph", [Span("unsaved work")])]
    recovery.keep(service.document, None)
    recovery.keep(service.document, tmp_path / "paper.sciribe")  # overwritten, not added
    [copy] = recovery.left_over()
    assert copy.title == "unsaved work" and copy.original == tmp_path / "paper.sciribe"
    restored = recovery.restore(copy)
    assert restored == service.document

    service.replace(restored, copy.original, edited=True)
    assert service.is_edited  # the recovered changes are not in the original file
    recovery.discard(service.document.id)
    assert recovery.left_over() == []


def test_view_state(tmp_path: Path) -> None:
    from sciribe.services import view_state

    state = view_state.ViewState(tmp_path / "view_state.json")
    assert state.get("d1") == {}
    state.update("d1", view="latex")
    state.update("d2", view="word")
    state.update("d1", panel="minimized")
    assert state.get("d1") == {"view": "latex", "panel": "minimized"}
    for n in range(view_state.MAX_DOCUMENTS + 5):
        state.update(f"x{n}", view="word")
    assert state.get("d1") == {}  # the oldest are forgotten


def test_new_document_opens_with_the_template_fields(tmp_path: Path) -> None:
    service = docs(tmp_path)
    # The default template, General Document (A4), opens with the title on, the
    # other fields off (switched on in the template dialog).
    assert [b.type for b in service.document.blocks] == ["title"]
    service.settings.set("app", ("new_documents", "template"), "ieee-conference")
    service = DocumentService(settings=service.settings)
    assert [b.type for b in service.document.blocks] == ["title", "authors", "abstract", "keywords"]
    # IEEE's abstract starts with its label as text the user may change.
    assert service.document.blocks[2].paragraphs == [[Span("Abstract—", label=True)]]
    assert service.document.blocks[3].spans == [Span("Index Terms—", label=True)]
    assert not service.is_edited and service.is_untouched


def test_authors_from_the_form_are_written_again_and_read_back_as_form_data(
    tmp_path: Path,
) -> None:
    service = docs(tmp_path)
    service.document.blocks = [b for b in service.document.blocks if b.type != "authors"]
    data = {
        "authors": [{"name": "Ada Lovelace", "email": "ada@example.org", "affiliations": ["a1"]}],
        "affiliations": [{"id": "a1", "organisation": "UiS", "city": "Stavanger"}],
    }
    service.set_authors(data)
    assert [b.type for b in service.document.blocks][:2] == ["title", "authors"]
    source = service.latex_source()
    assert "\\scauthorname{Ada Lovelace}" in source
    # The LaTeX view shows it unchanged: the authors stay form data, not hand-written.
    assert service.update_from_latex(source).ok
    assert service.authors()[1] is False
    assert service.authors()[0]["authors"][0]["name"] == "Ada Lovelace"
    # Edited by hand, then the form again.
    hand = source.replace("Ada Lovelace", "\\emph{Ada} Lovelace")
    assert service.update_from_latex(hand).ok
    assert service.authors()[1] is True
    service.set_authors(service.authors()[0])
    assert "Ada Lovelace" in service.latex_source()


def test_recent_keeps_ten_and_clears(tmp_path):
    """File → Open recent (2026-12-27): up to ten, newest first; Clear recent empties it
    and keeps the last folder."""
    from sciribe.services.recent import MAX_RECENT

    recent = RecentFiles(tmp_path / "recent.json")
    for n in range(12):
        path = tmp_path / f"paper {n}.sciribe"
        path.write_text("x")
        recent.add(path)
    names = [r.path.stem for r in recent.list()]
    assert MAX_RECENT == 10 and len(names) == 10 and names[0] == "paper 11"
    recent.clear()
    assert recent.list() == [] and recent.last_folder == tmp_path


def test_recent_folder_shown_short():
    from sciribe.ui.shell.files import short_folder

    home = Path.home()
    assert short_folder(home / "Papers") == "~/Papers"
    deep = home / "a" / ("long folder name " * 3).strip() / "Review drafts"
    assert short_folder(deep).startswith("…/") and short_folder(deep).endswith("Review drafts")


def _words(n: int, word: str = "word") -> list[Block]:
    return [Block("paragraph", [Span(" ".join([word] * n))])]


def test_text_lost_at_once(tmp_path: Path) -> None:
    service = docs(tmp_path)
    service.document.blocks = _words(1000)
    service.save(tmp_path / "paper")
    service.document.blocks = []
    assert service.text_lost() == 1000  # all of it
    service.document.blocks = _words(400)
    assert service.text_lost() == 600  # most of it
    service.document.blocks = _words(700)
    assert service.text_lost() == 0  # a part: an ordinary edit
    small = docs(tmp_path)
    small.document.blocks = _words(30)
    small.save(tmp_path / "note")
    small.document.blocks = _words(5)
    assert small.text_lost() == 0  # little text: no question
    small.document.blocks = []
    assert small.text_lost() == 30
    small.save()  # saved on purpose: the new text is what counts
    assert small.text_lost() == 0


def test_the_file_before_a_save_is_kept(tmp_path: Path) -> None:
    service = docs(tmp_path)
    service.last_save = LastSave(tmp_path / "last")
    service.document.blocks = _words(3, "first")
    path = service.save(tmp_path / "paper")
    assert not service.last_save.file(service.document.id).exists()  # nothing before
    service.document.blocks = _words(3, "second")
    service.save()
    kept = sciribe_file.read(service.last_save.file(service.document.id)).document
    assert kept.blocks[0].spans[0].text == "first first first"
    assert sciribe_file.read(path).document.blocks[0].spans[0].text == "second second second"


def test_a_save_that_reads_back_wrong_is_undone(tmp_path: Path, monkeypatch) -> None:
    service = docs(tmp_path)
    service.last_save = LastSave(tmp_path / "last")
    service.document.blocks = _words(3, "good")
    path = service.save(tmp_path / "paper")
    service.document.blocks = _words(3, "new")
    real = sciribe_file.write

    def broken(document, target, **kw):
        manifest = real(document, target, **kw)
        target.write_bytes(b"not a zip")  # the disk returned something else
        return manifest

    monkeypatch.setattr(sciribe_file, "write", broken)
    with pytest.raises(SaveCheckFailed):
        service.save()
    assert sciribe_file.read(path).document.blocks[0].spans[0].text == "good good good"
    assert service.is_edited  # still to save


def test_a_large_removal_is_saved(tmp_path: Path) -> None:
    service = docs(tmp_path)
    service.document.blocks = _words(1000, "kept")
    path = service.save(tmp_path / "paper")
    service.document.blocks = _words(100, "left")  # a section deleted on purpose
    assert not service.is_emptied()  # AutoSave goes on
    service.save()
    assert sciribe_file.word_count(sciribe_file.read(path).document) == 100
    service.document.blocks = []
    assert service.is_emptied()  # AutoSave skips an empty document; Save still saves
    service.save()
    assert not service.is_emptied()
