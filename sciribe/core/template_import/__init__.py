"""Templates made from a file (PLAN.md §7.1, Phase 7 steps 7h–7l): a LaTeX template
(.zip, .cls, .tex), a Word one (.docx, .dotx), a PDF, or a paper in any of these. What a
file gives exactly is read without AI; the AI (step 7i) adds what only reading the text
can give, marked ✦ until the user confirms it."""

from .extracted import Extracted, FileProblem, extract, template_data

__all__ = ["Extracted", "FileProblem", "extract", "template_data"]
