"""Importers and exporters (PLAN.md §11.2), registered by key; filled in Phase 7."""

from sciribe.core.registry import Registry

from .base import Exporter, Importer, ImportReport

IMPORTERS: Registry[Importer] = Registry("importer")
EXPORTERS: Registry[Exporter] = Registry("exporter")

__all__ = ["EXPORTERS", "IMPORTERS", "Exporter", "ImportReport", "Importer"]
