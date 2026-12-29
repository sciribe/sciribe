"""AI actions (PLAN.md §11.2), registered by key."""

from sciribe.core.registry import Registry

from . import (
    ask,
    elaborate,
    explain,
    find_citations,
    fix_latex,
    refine,
    refine_cite,
    suggest_abstract,
    suggest_keywords,
    suggest_title,
)
from .base import PromptAction

ACTIONS: Registry[PromptAction] = Registry("AI action")
ACTIONS.register(elaborate.ACTION.key, elaborate.ACTION)
ACTIONS.register(explain.ACTION.key, explain.ACTION)
ACTIONS.register(find_citations.ACTION.key, find_citations.ACTION)
ACTIONS.register(fix_latex.ACTION.key, fix_latex.ACTION)
ACTIONS.register(refine.ACTION.key, refine.ACTION)
ACTIONS.register(refine_cite.ACTION.key, refine_cite.ACTION)
ACTIONS.register(ask.ACTION.key, ask.ACTION)
ACTIONS.register(suggest_title.ACTION.key, suggest_title.ACTION)
ACTIONS.register(suggest_abstract.ACTION.key, suggest_abstract.ACTION)
ACTIONS.register(suggest_keywords.ACTION.key, suggest_keywords.ACTION)

__all__ = ["ACTIONS", "PromptAction"]
