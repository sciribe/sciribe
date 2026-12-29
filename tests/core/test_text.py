"""The interface text file (Phase 8d): every key the code asks for exists, every text
in the file is used, and placeholders are well formed."""

import re
import string
from pathlib import Path

import pytest

from sciribe.core.text import MissingText, texts, tx

ROOT = Path(__file__).parents[2] / "sciribe"
SOURCES = [p for p in ROOT.rglob("*.py")] + [
    p for p in (ROOT / "ui" / "components" / "src").rglob("*.js")
]
KEY = r"[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+"


def _code() -> str:
    return "\n".join(p.read_text("utf-8") for p in SOURCES)


def test_every_key_asked_for_exists():
    asked = set(re.findall(rf'\btx\(\s*["\']({KEY})["\']', _code()))
    assert asked, "no tx() calls found"
    assert sorted(asked - set(texts())) == []


def test_every_key_built_from_parts_matches_something():
    for prefix in re.findall(r'\btx\(\s*f["\']([a-z0-9_.]+)\{', _code()):
        assert any(k.startswith(prefix) for k in texts()), prefix


def test_every_text_is_used():
    code = _code()
    quoted = set(re.findall(rf'["\']({KEY})["\']', code))
    patterns = [
        re.compile(re.escape(prefix) + r"[a-z0-9_]+$")
        for prefix in re.findall(r'\btx\(\s*f["\']([a-z0-9_.]+)\{', code)
    ]
    unused = [
        k
        for k in texts()
        if k not in quoted
        and not any(p.match(k) for p in patterns)
        # the command names: the shortcuts' table asks for them by id
        and not (k.startswith("command.") and f'"{k.removeprefix("command.")}"' in code)
    ]
    assert unused == []


def _fields(text: str, key: str = "") -> set[str]:
    if key.startswith("editor."):  # src/text.js fills {name} and leaves other braces
        return set(re.findall(r"\{(\w+)\}", text))
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_placeholders_are_well_formed():
    for key, value in texts().items():
        forms = value.values() if isinstance(value, dict) else [value]
        fields = [_fields(str(f), key) for f in forms]  # raises on a broken { }
        assert all(f == fields[0] for f in fields), key
        for f in fields[0]:
            assert re.fullmatch(r"[a-z][a-z0-9_]*", f), (key, f)


def test_counts_and_placeholders():
    assert tx("status.words", n=1, count="1") == "1 word"
    assert tx("status.words", n=3, count="3") == "3 words"
    assert tx("menu.insert.one_column", template="IEEE") == "IEEE has one column"
    with pytest.raises(MissingText):
        tx("no.such.key")


def test_every_key_and_text_is_a_string():
    """YAML reads a bare yes, no, on or off as true or false: those must be quoted."""
    for key, value in texts().items():
        assert all(part.isidentifier() for part in key.split(".")), key
        forms = value.values() if isinstance(value, dict) else [value]
        assert all(isinstance(f, str) for f in forms), key


def test_no_key_twice():
    """A key written twice would hide the first text."""
    import yaml

    class Strict(yaml.SafeLoader):
        pass

    def mapping(loader, node):
        keys = [loader.construct_object(k) for k, _ in node.value]
        assert len(keys) == len(set(keys)), sorted(k for k in keys if keys.count(k) > 1)
        return loader.construct_mapping(node)

    Strict.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
    for path in (ROOT / "assets" / "text").glob("*.yaml"):
        yaml.load(path.read_text("utf-8"), Strict)  # noqa: S506


def test_every_editor_key_written_exists():
    """The editor's keys, also those picked in a condition: tx(on ? "editor.a" : "editor.b")."""
    written = set(re.findall(r'["\'](editor(?:\.[a-z0-9_]+){2,})["\']', _code()))
    assert written
    assert sorted(written - set(texts())) == []


def test_dates_and_documents():
    from datetime import date

    from sciribe.core.text import date_text, document, month_year

    assert date_text(date(2026, 12, 27)) == "27 Dec"
    assert date_text(date(2025, 3, 4), year=True, clock="14:20") == "4 Mar 2025 14:20"
    assert month_year(date(2026, 12, 1)) == "December 2026"
    assert len(tx("dates.months").split()) == len(tx("dates.months_short").split()) == 12
    assert document("EULA.md").strip() and document("PRIVACY.md").startswith("# Privacy")


def test_a_placeholder_may_be_named_key():
    """`{key}` is a placeholder in some texts (the AI setup's saved key)."""
    assert "abc" in tx("ai_setup.saved", key="abc")
