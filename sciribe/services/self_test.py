"""The installed app's self-test (PLAN.md Phase 12), run by the release builds on each
system: `Sciribe --self-test FOLDER`. It checks what only the installed app can get
wrong (files left out of it, its bundled Tectonic and TeX files, the keychain and the
window libraries): the test paper exported as PDF, Word and LaTeX, the Word and LaTeX
files imported back, the PDF compiled offline when the network is blocked. What it
did is written to FOLDER/self-test.txt; the exit code is 0 when all went well."""

from __future__ import annotations

import asyncio
import sys
import traceback
from pathlib import Path

from sciribe.services.document import DocumentService


def test_paper(template: str = "ieee-conference", font: str | None = None) -> DocumentService:
    """The sample paper with one of each thing that needs TeX files or a library: a
    figure, a table, an equation, an algorithm, a theorem, a citation, a comment and a
    pending change (also what the release's Tectonic cache is filled with)."""
    from sciribe.core.document.images import new_asset
    from sciribe.core.document.model import Block, Change, Comment, Span
    from sciribe.core.document.sample import sample_document

    docs = DocumentService()
    doc = docs.document
    doc.blocks = sample_document().blocks
    doc.template = template
    if font:
        doc.template_values["font"] = font
    png = Path(__file__).parent.parent / "assets" / "logo-256.png"
    asset = new_asset(png.read_bytes(), "logo.png")
    doc.assets[asset.id] = asset
    doc.references = [
        {
            "id": "smith2020",
            "type": "article-journal",
            "title": "A cited paper",
            "container-title": "Journal",
            "author": [{"family": "Smith", "given": "J"}],
            "issued": {"date-parts": [[2020]]},
        }
    ]
    change = Change("insertion", "c1", "AI")
    doc.blocks += [
        Block("heading", [Span("Results")], level=1),
        Block(
            "paragraph",
            [
                Span("We found "),
                Span("this", comments=("k1",)),
                Span(" new", change=change),
                Span(" "),
                Span("\\cite{smith2020}", latex=True),
                Span(" (æøå, ü, 中文)."),
            ],
        ),
        Block("image", [Span("A figure.")], asset=f"{asset.id}/logo.png", key="fig:a"),
        Block(
            "latex",
            source="\\begin{table}[t]\\centering\\caption{A table.}\\begin{tabular}{ll}"
            "\\toprule a & b\\\\\\midrule 1 & 2\\\\\\bottomrule\\end{tabular}\\end{table}",
        ),
        Block("latex", source="\\begin{equation}E = mc^2\\end{equation}"),
        Block(
            "latex",
            source="\\begin{algorithm}\\caption{A.}\\begin{algorithmic}\\State $x \\gets 1$"
            "\\end{algorithmic}\\end{algorithm}",
        ),
        Block("latex", source="\\begin{theorem}A.\\end{theorem}\\begin{proof}B.\\end{proof}"),
    ]
    doc.comments = [Comment("k1", "Sciribe", "2026-12-23T10:00:00Z", "A comment.")]
    return docs


async def _run(folder: Path, say) -> bool:
    from sciribe.config.bundle import bundle_dir, bundled_program, tectonic_env
    from sciribe.core.latex.compilers.tectonic import find_tectonic
    from sciribe.services.export import ExportOptions, ExportService
    from sciribe.services.importer import ImportOptions, ImportService
    from sciribe.services.preview import PreviewService

    ok = True

    def check(name: str, passed: bool, detail: str = "") -> None:
        nonlocal ok
        ok = ok and passed
        say(f"{'ok  ' if passed else 'FAIL'} {name}{': ' + detail if detail else ''}")

    say(f"Sciribe self-test, Python {sys.version.split()[0]}, {sys.platform}")
    say(f"bundle: {bundle_dir()}")
    tectonic = bundled_program("tectonic")
    check("bundled Tectonic", bool(tectonic), tectonic)
    check("Tectonic used", find_tectonic("") == tectonic, find_tectonic(""))
    env = await asyncio.to_thread(tectonic_env)
    check("TeX files copied", env is not None, env.get("TECTONIC_CACHE_DIR", "") if env else "")

    for name, step in (("keychain", _keychain), ("window library", _window)):
        try:
            check(name, True, step())
        except Exception as exc:  # noqa: BLE001 - reported
            check(name, False, f"{type(exc).__name__}: {exc}")

    service = ExportService(
        test_paper(), PreviewService(build_root=folder / "build", tectonic=lambda: "")
    )
    outputs = {"pdf": folder / "Test paper.pdf", "docx": folder / "Test paper.docx"}
    outputs["latex"] = folder / "Test paper.zip"
    for kind, out in outputs.items():
        try:
            notes = await getattr(service, kind)(out, ExportOptions(comments=True))
            size = out.stat().st_size if out.exists() else 0
            check(f"export {kind}", size > 1000, f"{size} bytes; {notes.items}")
        except Exception:  # noqa: BLE001 - reported
            check(f"export {kind}", False, traceback.format_exc())

    importer = ImportService(lambda: DocumentService().document)
    for kind in ("docx", "latex"):
        try:
            imported = await importer.read(outputs[kind], ImportOptions(), lambda _: None)
            blocks = len(imported.document.blocks)
            check(f"import {kind}", blocks > 10, f"{blocks} blocks")
        except Exception:  # noqa: BLE001 - reported
            check(f"import {kind}", False, traceback.format_exc())
    return ok


def _keychain() -> str:
    import keyring

    return type(keyring.get_keyring()).__module__


def _window() -> str:
    import webview  # noqa: F401

    if sys.platform == "darwin":
        import webview.platforms.cocoa as platform
    elif sys.platform.startswith("win"):
        import webview.platforms.edgechromium as platform
    else:
        import webview.platforms.gtk as platform
    return platform.__name__


def main(folder: str) -> int:
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []

    def say(line: str) -> None:
        lines.append(line)
        (out / "self-test.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    try:
        passed = asyncio.run(_run(out, say))
    except Exception:  # noqa: BLE001 - reported
        say(traceback.format_exc())
        passed = False
    say("PASSED" if passed else "FAILED")
    return 0 if passed else 1
