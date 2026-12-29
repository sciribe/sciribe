"""The tour's sample paper (PLAN.md §2.5.3)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from sciribe.core.fileformat import sciribe_file
from sciribe.core.text import tx
from sciribe.ui.shell import tour

ROOT = Path(__file__).parents[2]


def _builder():
    spec = importlib.util.spec_from_file_location(
        "build_sample", ROOT / "tools/sample/build_sample.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_sample_paper_has_what_the_tour_points_at() -> None:
    paper = tour.sample_paper()
    assert paper.pending_changes() == {"ai-sample"}
    authors = {s.change.author for b in paper.blocks for s in b.spans if s.change}
    assert authors == {"AI"}
    figure = next(b for b in paper.blocks if b.type == "image")
    assert figure.asset in {a.ref for a in paper.assets.values()}
    assert len(paper.references) == 1
    assert any(tour.SAMPLE_SENTENCE in s.text for b in paper.blocks for s in b.spans)


def test_each_opening_is_a_new_paper() -> None:
    assert tour.sample_paper().id != tour.sample_paper().id


def test_the_bundled_sample_is_built_from_its_source() -> None:
    def content(paper) -> list:
        return [
            (
                b.type,
                [(s.text, s.change and s.change.kind) for s in b.spans],
                [[s.text for s in p] for p in b.paragraphs],
                b.keywords,
                b.asset.split("/")[-1],
            )
            for b in paper.blocks
        ]

    built = _builder().build()
    bundled = sciribe_file.read(tour.SAMPLE).document
    assert content(built) == content(bundled)
    assert built.references == bundled.references
    # Run tools/sample/build_sample.py after changing the sample's source.


def test_the_tour_texts_are_there() -> None:
    for key in ("text", "toolbar", "ai_toolbar", "tracked_change", "template", "references"):
        assert tx(f"tour.{key}")
    assert "IEEE" in tx("tour.preview", name="IEEE Conference")
