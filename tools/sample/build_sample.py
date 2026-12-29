"""Build the tour's sample paper, sciribe/assets/sample/sample.sciribe.

The source is main.tex, refs.bib and recall.png in this folder. The paper is read with
Sciribe's own LaTeX import, and one pending AI change is added, so the tour has a
tracked change to point at. Run it again after changing the source:

    uv run python tools/sample/build_sample.py
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

from sciribe.core.document.model import Change, Document, Span
from sciribe.core.fileformat import sciribe_file
from sciribe.core.io.import_latex import read_latex_paper

HERE = Path(__file__).parent
OUT = HERE.parents[1] / "sciribe" / "assets" / "sample" / "sample.sciribe"
# The AI's suggestion: "a list of words" becomes "a list of 30 words".
OLD = "a list of words"
CREATED = "2026-12-29T00:00:00Z"  # fixed, so the file is the same on every build


def build() -> Document:
    imported, _ = read_latex_paper(HERE / "main.tex", Document(id="0" * 32))
    document = imported.document
    for block in document.blocks:
        for i, span in enumerate(block.spans):
            if OLD in span.text and not span.latex:
                before, after = span.text.split(OLD, 1)
                change = "ai-sample"
                block.spans[i : i + 1] = [
                    dataclasses.replace(span, text=before + "a list of "),
                    Span("words", change=Change("deletion", change, "AI")),
                    Span("30 words", change=Change("insertion", change, "AI")),
                    dataclasses.replace(span, text=after),
                ]
                return document
    raise SystemExit(f"'{OLD}' is not in the sample's text")


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    sciribe_file.write(build(), OUT, created=CREATED)
    print(f"Wrote {OUT.relative_to(HERE.parents[1])} ({OUT.stat().st_size} bytes)")
