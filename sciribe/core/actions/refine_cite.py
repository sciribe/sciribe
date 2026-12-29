"""Refine & cite (PLAN.md §12 step 8c-2): the papers for the selection's claims found
as Find citations finds them, then the passage improved as Refine does and the papers
cited where they support it, each citation its own tracked change. Its steps are
core/citations/citing.py; its prompt defaults/prompts/refine_cite.yaml."""

from __future__ import annotations

from .base import PromptAction
from .elaborate import clean_result

ACTION = PromptAction(
    "refine_cite", "Refine & cite", clean_result, result="cited-change", needs_sources=True
)
