"""The user's own templates (PLAN.md §7.1, Phase 7 step 7b-2b)."""

from __future__ import annotations

from pathlib import Path

from sciribe.core.document.model import Document
from sciribe.core.fileformat.sciribe_file import read, write
from sciribe.core.latex.templates import template_for
from sciribe.core.latex.writer import document_preamble
from sciribe.services.template_library import TemplateLibrary, builtin_name


def test_saved_overwritten_and_named(tmp_path: Path) -> None:
    library = TemplateLibrary(tmp_path / "templates")
    saved = library.save(
        "Lab report", "General", "report-a4", {"line_stretch": 1.5, "author_details": ("email",)}
    )
    assert saved["key"].startswith("user-")
    t = library.template(saved["key"])
    assert t is not None and t.custom and t.class_key == "report-a4"
    assert (t.name, t.category, t.line_stretch, t.author_details) == (
        "Lab report",
        "General",
        1.5,
        ("email",),
    )
    again = library.save("Lab report 2", "General", "report-a4", {}, saved["key"])
    assert [d["name"] for d in library.all()] == ["Lab report 2"] and again["key"] == saved["key"]
    assert library.by_name("  lab   REPORT 2 ")["key"] == saved["key"]
    assert builtin_name("ieee conference") == "IEEE Conference"
    assert builtin_name("Article, two columns (A4)") == "Article, two columns (A4)"
    assert builtin_name("Lab report") is None


def test_a_paper_carries_its_saved_template(tmp_path: Path) -> None:
    library = TemplateLibrary(tmp_path / "templates")
    saved = library.save("Wide", "General", "article-one-column-a4", {"margin_left": 15.0})
    doc = Document(template=saved["key"], template_custom=saved, template_values={"size_pt": 12})
    t = template_for(doc)
    assert (t.name, t.margin_left, t.size_pt) == ("Wide", 15.0, 12)
    # The LaTeX for what differs from the built-in it is made from.
    assert "\\geometry{" in document_preamble(doc) and "left=15mm" in document_preamble(doc)
    write(doc, tmp_path / "p.sciribe")
    back = read(tmp_path / "p.sciribe").document
    assert back.template_custom["name"] == "Wide" and template_for(back).margin_left == 15.0
    # Without its copy (another computer's library has nothing), the key alone falls back.
    assert template_for(Document(template=saved["key"])).custom is False
