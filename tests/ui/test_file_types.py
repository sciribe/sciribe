"""Every file type Sciribe gives the system's file dialog passes pywebview's check
(on Windows a rejected one meant no dialog: Export did nothing)."""

import pytest
from webview.util import parse_file_type

from sciribe.core.io.export import FORMATS
from sciribe.services.importer import FILE_TYPES as IMPORT_TYPES
from sciribe.ui.panels.references_panel import REFERENCE_TYPES
from sciribe.ui.shell.files import FILE_TYPES
from sciribe.ui.shell.main_window import IMAGE_TYPES
from sciribe.ui.shell.window_host import export_file_types

EXPORT = export_file_types([[k, label, ext] for k, (label, ext) in FORMATS.items()])
TEMPLATE = (
    "A paper (*.tex;*.zip;*.docx;*.pdf)",
    "A template (*.zip;*.cls;*.tex;*.docx;*.dotx;*.pdf)",
)


@pytest.mark.parametrize(
    "file_type", [*EXPORT, *IMPORT_TYPES, *REFERENCE_TYPES, *FILE_TYPES, *IMAGE_TYPES, *TEMPLATE]
)
def test_pywebview_accepts(file_type: str) -> None:
    parse_file_type(file_type)


def test_export_types() -> None:
    assert EXPORT == ("PDF (*.pdf)", "Word (*.docx)", "LaTeX (*.zip)")
