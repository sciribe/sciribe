"""What can run without the internet (PLAN.md §2.8). It depends on the model and the
action: a cloud model always needs the internet; a model on this computer needs it only
for actions that search the citation sources."""

from __future__ import annotations

from sciribe.core.text import tx


def needs_internet(*, local: bool, needs_sources: bool) -> bool:
    return not local or needs_sources


def offline_reason(*, local: bool, needs_sources: bool, provider: str) -> str:
    """Why an action can't run while offline (empty if it can)."""
    if needs_sources:
        return tx("ai.needs_the_internet_to_search")
    if not local:
        return tx("ai.needs_the_internet_to_reach", provider=provider)
    return ""
