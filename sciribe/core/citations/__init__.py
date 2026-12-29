"""Citation sources (PLAN.md §11.2), registered by key; filled in Phase 4."""

from sciribe.core.registry import Registry

from .base import CitationSource

CITATION_SOURCES: Registry[CitationSource] = Registry("citation source")

__all__ = ["CITATION_SOURCES", "CitationSource"]
