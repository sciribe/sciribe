from pathlib import Path

import pytest

from sciribe.config.store import SettingsStore


def store(tmp_path: Path, env: dict | None = None) -> SettingsStore:
    return SettingsStore(tmp_path, environ=env or {})


def test_defaults_when_nothing_is_changed(tmp_path: Path) -> None:
    s = store(tmp_path)
    assert s.get("ai").model == "recommended"
    assert s.get("app").new_documents.view == "word"
    assert s.get("ollama").host == "http://127.0.0.1:11434"
    assert s.errors == []
    assert list(tmp_path.iterdir()) == []  # nothing is written until something changes


def test_user_file_overrides_and_keeps_comments(tmp_path: Path) -> None:
    (tmp_path / "ai.yaml").write_text("# my note\nversion: 1\nmodel: llama3.1:8b  # faster\n")
    s = store(tmp_path)
    assert s.get("ai").model == "llama3.1:8b"
    s.set("ai", ("timeout_seconds",), 120)
    text = (tmp_path / "ai.yaml").read_text()
    assert "# my note" in text and "# faster" in text and "timeout_seconds: 120" in text
    assert s.get("ai").timeout_seconds == 120


def test_only_changes_are_written(tmp_path: Path) -> None:
    s = store(tmp_path)
    s.set("app", ("new_documents", "view"), "latex")
    assert "view: latex" in (tmp_path / "app.yaml").read_text()
    assert "spellcheck" not in (tmp_path / "app.yaml").read_text()
    s.set("app", ("new_documents", "view"), "word")  # back to the default: removed
    text = (tmp_path / "app.yaml").read_text()
    assert "view" not in text and "new_documents" not in text
    assert s.get("app").new_documents.view == "word"


def test_bad_values_are_reported_with_line_and_default_used(tmp_path: Path) -> None:
    (tmp_path / "ai.yaml").write_text("version: 1\nmodel: mistral\ntimeout_seconds: 2\nmodle: x\n")
    s = store(tmp_path)
    assert s.get("ai").model == "mistral"  # the valid value still applies
    assert s.get("ai").timeout_seconds == 300
    messages = [str(e) for e in s.errors]
    assert any(m.startswith("ai.yaml, line 3: 'timeout_seconds'") for m in messages)
    assert "ai.yaml, line 4: unknown setting 'modle' is ignored" in messages


def test_unreadable_and_newer_files_fall_back_to_defaults(tmp_path: Path) -> None:
    (tmp_path / "ai.yaml").write_text("model: [unclosed\n")
    (tmp_path / "app.yaml").write_text("version: 7\nnew_documents:\n  view: latex\n")
    s = store(tmp_path)
    assert s.get("ai").model == "recommended"
    assert s.get("app").new_documents.view == "word"
    assert {e.file for e in s.errors} == {"ai.yaml", "app.yaml"}


def test_environment_overrides(tmp_path: Path) -> None:
    env = {
        "SCIRIBE_AI__MODEL": "gemma3:4b",
        "SCIRIBE_APP__NEW_DOCUMENTS__SPELLCHECK": "false",
        "SCIRIBE_OLLAMA_HOST": "http://lab-gpu:11434/",
        "SCIRIBE_AI__TIMEOUT_SECONDS": "never",
    }
    s = store(tmp_path, env)
    assert s.get("ai").model == "gemma3:4b"
    assert s.get("app").new_documents.spellcheck is False
    assert s.get("ollama").host == "http://lab-gpu:11434"
    assert s.env_var("ai", ("model",)) == "SCIRIBE_AI__MODEL"
    assert s.get("ai").timeout_seconds == 300
    assert any("SCIRIBE_AI__TIMEOUT_SECONDS" in str(e) for e in s.errors)


def test_set_rejects_values_that_are_not_allowed(tmp_path: Path) -> None:
    s = store(tmp_path)
    with pytest.raises(ValueError, match="^must start with http:// or https://$"):
        s.set("ollama", ("host",), "lab-gpu:11434")
    s.set("ollama", ("host",), " http://lab-gpu:11434/ ")
    assert s.get("ollama").host == "http://lab-gpu:11434"


def test_the_ai_reading_switch_turns_off_with_an_older_file(tmp_path: Path) -> None:
    # The user's file from before 2026-12-22: Settings couldn't turn the switch off.
    (tmp_path / "app.yaml").write_text(
        "version: 1\ntemplates:\n  ai_asked: 2\n  ai_read: false\n  ai_agreed: true\n"
    )
    s = store(tmp_path)
    assert s.get("app").templates.ai_read is False
    s.set("app", ("templates", "ai_read"), True)
    s.set("app", ("templates", "ai_read"), False)
    assert s.get("app").templates.ai_read is False
    assert "ai_asked" not in (tmp_path / "app.yaml").read_text()
