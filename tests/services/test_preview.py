import asyncio
from pathlib import Path

import pytest

from sciribe.core.latex.compilers import COMPILERS, CompileResult
from sciribe.services.preview import PreviewService


@pytest.fixture
def fake_compiler(monkeypatch):
    calls: list[str] = []

    async def fake(source: str, build_dir: Path, **_) -> CompileResult:
        calls.append(source)
        await asyncio.sleep(0.05)
        build_dir.mkdir(parents=True, exist_ok=True)
        pdf = build_dir / "main.pdf"
        pdf.write_bytes(b"%PDF-fake")
        (build_dir / "main.synctex.gz").write_bytes(b"sync")
        return CompileResult(True, pdf, 0.05)

    # The registered compiler is swapped for the fake (PLAN.md §11.2).
    monkeypatch.setattr(COMPILERS.get("tectonic"), "compile", fake)
    return calls


def test_debounce_compiles_only_the_latest_text(fake_compiler, tmp_path) -> None:
    async def run() -> PreviewService:
        service = PreviewService(debounce=0.1, build_root=tmp_path)
        for text in ("a", "ab", "abc"):
            service.request(text)
            await asyncio.sleep(0.02)
        await asyncio.sleep(0.4)
        return service

    service = asyncio.run(run())
    assert fake_compiler == ["abc"]
    assert service.state.status == "ok" and service.state.version == 1


def test_pdf_comes_with_synctex_and_source(fake_compiler, tmp_path) -> None:
    async def run() -> PreviewService:
        service = PreviewService(debounce=0.01, build_root=tmp_path)
        service.request("x")
        await asyncio.sleep(0.2)
        return service

    service = asyncio.run(run())
    assert service.state.source == "x"
    assert service.state.synctex and service.state.synctex.read_bytes() == b"sync"


def test_empty_document_is_not_compiled(fake_compiler, tmp_path) -> None:
    async def run() -> PreviewService:
        service = PreviewService(debounce=0.01, build_root=tmp_path)
        service.request("\\documentclass{article}\n\\begin{document}\n\n\n\\end{document}\n")
        await asyncio.sleep(0.1)
        return service

    service = asyncio.run(run())
    assert fake_compiler == [] and service.state.status == "empty"


def test_blank_lines_alone_count_as_empty(fake_compiler, tmp_path) -> None:
    async def run() -> PreviewService:
        service = PreviewService(debounce=0.01, build_root=tmp_path)
        body = "\\scblank\n\n\\clearpage\n\n\\scblank"
        service.request(
            f"\\documentclass{{article}}\n\\begin{{document}}\n{body}\n\\end{{document}}\n"
        )
        await asyncio.sleep(0.1)
        return service

    service = asyncio.run(run())
    assert fake_compiler == [] and service.state.status == "empty"


def test_a_change_is_blamed_only_when_the_paper_compiled_without_it(monkeypatch, tmp_path) -> None:
    from sciribe.core.latex.compilers import CompileError

    async def fake(source: str, build_dir: Path, **_) -> CompileResult:
        if "BROKEN" in source:
            return CompileResult(
                False, None, 0.01, [CompileError("Undefined control sequence.", 9)]
            )
        return CompileResult(True, build_dir / "main.pdf", 0.01)

    monkeypatch.setattr(COMPILERS.get("tectonic"), "compile", fake)
    service = PreviewService(build_root=tmp_path)
    assert asyncio.run(service.breaks("good", "good too")) == []
    errors = asyncio.run(service.breaks("good", "BROKEN now"))
    assert [(e.message, e.line) for e in errors] == [("Undefined control sequence.", 9)]
    # The paper didn't compile before: the change isn't blamed.
    assert asyncio.run(service.breaks("BROKEN before", "BROKEN after")) == []


def test_citations_compile_fully_when_what_is_cited_changes(monkeypatch, tmp_path) -> None:
    """One quick pass leaves a new citation as [?]: a change to the keys cited or the
    .bib compiles fully, with the .bib beside the source (PLAN.md §3, step 1a)."""
    runs: list[tuple[bool, dict]] = []

    async def fake(source: str, build_dir: Path, *, draft=False, files=None, **_) -> CompileResult:
        runs.append((draft, dict(files or {})))
        build_dir.mkdir(parents=True, exist_ok=True)
        pdf = build_dir / "main.pdf"
        pdf.write_bytes(b"%PDF-fake")
        return CompileResult(True, pdf, 0.01)

    monkeypatch.setattr(COMPILERS.get("tectonic"), "compile", fake)
    doc = "\\documentclass{article}\n\\begin{document}\n%s\n\\end{document}\n"

    async def run() -> None:
        service = PreviewService(debounce=0.01, build_root=tmp_path)
        bib = {"references.bib": "@misc{a, title={A}}"}
        service.files = lambda: bib
        for body in ("Text.", "Text \\cite{a}.", "More text \\cite{a}.", "\\cite{a,b}."):
            service.request(doc % body)
            await asyncio.sleep(0.1)
        bib = {"references.bib": "@misc{a, title={A2}}"}
        service.request(doc % "Again \\cite{a,b}.")
        await asyncio.sleep(0.1)

    asyncio.run(run())
    # No citation: quick; a first citation: full; same keys: quick; a new key: full;
    # the .bib changed: full. The .bib is always given.
    assert [draft for draft, _ in runs] == [True, False, True, False, False]
    assert all("references.bib" in files for _, files in runs)


def test_a_changed_bib_compiles_again_with_the_same_text(fake_compiler, tmp_path) -> None:
    """Removing a reference changes only the .bib: the preview still follows."""

    async def run() -> None:
        service = PreviewService(debounce=0.01, build_root=tmp_path)
        bib = {"references.bib": "@misc{a, title={A}}"}
        service.files = lambda: bib
        service.request("x \\cite{a}")
        await asyncio.sleep(0.15)
        service.request("x \\cite{a}")  # nothing new: not compiled
        await asyncio.sleep(0.15)
        bib = {"references.bib": ""}
        service.request("x \\cite{a}")
        await asyncio.sleep(0.15)

    asyncio.run(run())
    assert len(fake_compiler) == 2


def test_another_style_is_prepared_and_compiled(monkeypatch, tmp_path) -> None:
    """A citation style other than the template's: the citations are written out
    before compiling (no BibTeX), the style is part of what the PDF shows, and back
    in the template's style the citations compile fully again (PLAN.md §3, 6a-2)."""
    runs: list[tuple[bool, str]] = []

    async def fake(source: str, build_dir: Path, *, draft=False, **_) -> CompileResult:
        runs.append((draft, source))
        build_dir.mkdir(parents=True, exist_ok=True)
        pdf = build_dir / "main.pdf"
        pdf.write_bytes(b"%PDF-fake")
        return CompileResult(True, pdf, 0.01)

    monkeypatch.setattr(COMPILERS.get("tectonic"), "compile", fake)
    paper = "\\documentclass{article}\n\\begin{document}\nText \\cite{a}.\n\\end{document}\n"
    style = {"key": ""}

    async def prepare(source: str) -> str:
        return source.replace("\\cite{a}", "(A, 2020)") if style["key"] else source

    async def run() -> None:
        service = PreviewService(debounce=0.01, build_root=tmp_path)
        service.prepare = prepare
        service.key = lambda: style["key"]
        for key in ("", "apa", "apa", ""):
            style["key"] = key
            service.request(paper)
            await asyncio.sleep(0.1)

    asyncio.run(run())
    # Template's: full; APA: written out, quick; the same again: not compiled;
    # the template's again: full, as the quick pass would leave [?].
    assert [(draft, "(A, 2020)" in source) for draft, source in runs] == [
        (False, False),
        (True, True),
        (False, False),
    ]
