"""Refine: improve the clarity, flow and grammar of the selected text, keeping its
meaning (PLAN.md §2.4). The result becomes a tracked change; the prompt is
defaults/prompts/refine.yaml."""

from __future__ import annotations

from .base import PromptAction
from .elaborate import clean_result

ACTION = PromptAction("refine", "Refine", clean_result)
