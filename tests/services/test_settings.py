from pathlib import Path

import pytest

from sciribe.config.store import SettingsStore
from sciribe.core.events import EventBus
from sciribe.services.document import DocumentService
from sciribe.services.settings import SettingsService


def service(tmp_path: Path) -> SettingsService:
    return SettingsService(EventBus(), SettingsStore(tmp_path, environ={}))


def test_new_documents_follow_the_settings(tmp_path: Path) -> None:
    settings = service(tmp_path)
    settings.set("app", ("new_documents", "language"), "de-DE")
    settings.set("app", ("new_documents", "spellcheck"), False)
    document = DocumentService(settings=settings).new_document()
    assert (document.template, document.language, document.spellcheck) == (
        "document-a4",
        "de-DE",
        False,
    )


def test_default_template_must_exist(tmp_path: Path) -> None:
    settings = service(tmp_path)
    with pytest.raises(ValueError, match="no template"):
        settings.set("app", ("new_documents", "template"), "acm")
    (tmp_path / "app.yaml").write_text("version: 1\nnew_documents:\n  template: acm\n")
    settings.store.reload()
    assert settings.new_document_template() == "document-a4"  # unknown: the default


def test_changes_are_announced(tmp_path: Path) -> None:
    settings = service(tmp_path)
    seen = []
    settings.bus.subscribe("settings.changed", lambda file, path: seen.append((file, path)))
    settings.set("ai", ("model",), "gemma3:4b")
    assert seen == [("ai", ("model",))]


def test_reset_all_shortcuts(tmp_path: Path) -> None:
    settings = service(tmp_path)
    shipped = settings.shortcuts()
    assert not settings.shortcuts_changed()
    settings.set_shortcut("help.palette", "")
    settings.set_shortcut("file.save", "Mod+Shift+F9")
    assert settings.shortcuts_changed()
    settings.reset_shortcuts()
    assert not settings.shortcuts_changed()
    assert settings.shortcuts() == shipped
    assert service(tmp_path).shortcuts() == shipped  # kept in the file too
