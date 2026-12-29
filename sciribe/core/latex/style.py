"""The LaTeX the AI is asked to write in the LaTeX view (PLAN.md §2.4, steps 10b-4 and
10b-6): the forms in defaults/structures.yaml, which Sciribe draws in the Word view and
loads for the preview, with algorithms in the style the paper already uses."""

from __future__ import annotations

from sciribe.core.document.model import Document
from sciribe.core.structures import latex_note

from .writer import algorithm_style


def latex_style(document: Document) -> str:
    """The note on the paper's LaTeX for the model: the forms to use, the algorithm
    style the paper already uses (algpseudocode when it has none), and what not to
    write."""
    sources = "\n".join(b.source for b in document.blocks if b.type == "latex")
    return latex_note(algorithm_style(sources) or "algpseudocode")
