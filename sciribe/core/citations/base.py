"""The citation source interface (PLAN.md §4, §11.2); the sources arrive in Phase 4
(openalex, crossref, arxiv, semantic_scholar, pubmed)."""

from __future__ import annotations

from typing import Any, Protocol


class CitationSource(Protocol):
    name: str

    async def search(self, query: str, limit: int = 10) -> list[dict[str, Any]]: ...

    async def lookup_by_id(self, identifier: str) -> dict[str, Any] | None: ...

    async def verify(self, reference: dict[str, Any]) -> bool: ...
