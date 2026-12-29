"""Phase 0 measurement: how long the live preview takes to compile (PLAN.md §2.3, §13).

    uv run python scripts/measure_preview.py

For three paper lengths, compiles once in a fresh build folder and then after
five small edits, and prints the times. Tectonic's package cache must already
be filled (run the app or this script once).
"""

from __future__ import annotations

import asyncio
import statistics
import tempfile
from pathlib import Path

from sciribe.core.document.model import Span
from sciribe.core.document.sample import sample_document
from sciribe.core.latex.compilers.tectonic import compile_latex
from sciribe.core.latex.writer import write_document


async def measure(repeat: int, draft: bool) -> tuple[int, int, float, list[float]]:
    doc = sample_document(repeat)
    words = sum(len(b.text.split()) for b in doc.blocks)
    with tempfile.TemporaryDirectory() as tmp:
        build = Path(tmp)
        first = await compile_latex(write_document(doc).text, build, draft=draft)
        assert first.ok, first.errors
        edits = []
        for n in range(5):
            block = doc.blocks[1 + n]
            block.spans = block.spans + [Span(f" Edit {n}.")]
            result = await compile_latex(write_document(doc).text, build, draft=draft)
            assert result.ok, result.errors
            edits.append(result.seconds)
        pages = (build / "main.pdf").read_bytes().count(b"/Type /Page\n") or None
    return words, pages or 0, first.seconds, edits


async def main() -> None:
    header = f"{'mode':>8} {'words':>6} {'first (s)':>10} {'edits median (s)':>17} {'max (s)':>8}"
    print(header)
    for draft in (False, True):
        for repeat in (1, 6, 12):
            words, _, first, edits = await measure(repeat, draft)
            mode = "draft" if draft else "full"
            median, worst = statistics.median(edits), max(edits)
            print(f"{mode:>8} {words:>6} {first:>10.2f} {median:>17.2f} {worst:>8.2f}")


if __name__ == "__main__":
    asyncio.run(main())
