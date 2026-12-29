"""The importer and exporter interfaces (PLAN.md §7, §11.2); the modules arrive in
Phase 7 (docx, odt, latex, overleaf_zip; docx, latex_zip, pdf)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from sciribe.core.document.model import Document


@dataclass
class ImportReport:
    """What came across, what was approximated and what was left out."""

    notes: list[str] = field(default_factory=list)


class Importer(Protocol):
    name: str

    def can_import(self, path: Path) -> bool: ...

    def import_(self, path: Path) -> tuple[Document, ImportReport]: ...


class Exporter(Protocol):
    name: str

    def export(self, document: Document, path: Path, options: dict[str, Any]) -> None: ...
