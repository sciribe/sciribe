"""What a failed compile shows (PLAN.md Phase 9 steps 9a, 9c, 9f), with real Tectonic."""

import asyncio
import shutil
from pathlib import Path

import pytest

from sciribe.core.latex import problems
from sciribe.core.latex.compilers import COMPILERS, CompileResult, CompilerMissing
from sciribe.services import preview as preview_module
from sciribe.services.preview import PreviewService

needs_tectonic = pytest.mark.skipif(shutil.which("tectonic") is None, reason="no Tectonic")

PAPER = r"""\documentclass{article}
\begin{document}

First paragraph.

\begin{equation}
a = \frac{1}{
\end{equation}

Third paragraph.

\end{document}
"""


def _run(source: str, tmp_path: Path) -> PreviewService:
    async def run() -> PreviewService:
        service = PreviewService(debounce=0.01, build_root=tmp_path)
        service.request(source, immediately=True)
        for _ in range(600):
            await asyncio.sleep(0.1)
            if service.state.status in ("ok", "error"):
                break
        return service

    return asyncio.run(run())


def test_body_chunks_keep_lines_and_environments():
    chunks = problems.body_chunks(PAPER)
    assert [(c.first, c.last) for c in chunks] == [(4, 4), (6, 8), (10, 10)]
    left = problems.without(PAPER, [chunks[1]])
    assert left.count("\n") == PAPER.count("\n")
    assert "This block has a problem" in left and "frac" not in left


def test_warnings_from_the_source():
    source = (
        "\\documentclass{article}\\begin{document}\n\\cite{a,b} \\ref{fig:x} \\label{sec:y}"
        "\\ref{sec:y}\n% \\cite{c}\n\\end{document}"
    )
    found = problems.warnings(source, "@article{a,\n title={T}}")
    assert found == {"citations": ["b"], "references": ["fig:x"]}
    text = problems.warning_text(found)
    assert text == "1 citation not found · 1 cross-reference without a target"


@needs_tectonic
def test_a_broken_block_is_left_out(tmp_path):
    service = _run(PAPER, tmp_path)
    state = service.state
    assert state.status == "ok" and state.pdf and state.source == PAPER
    assert state.problem.kind == "block" and len(state.problem.left_out) == 1
    assert state.problem.left_out[0].first == 6 and "frac" in state.problem.left_out[0].text
    assert "!" in state.log or "error" in state.log.lower()


@needs_tectonic
def test_a_broken_preamble(tmp_path):
    source = PAPER.replace("\\begin{document}", "\\usepackage{nosuchpackage}\n\\begin{document}")
    source = source.replace("\\frac{1}{", "1")
    state = _run(source, tmp_path).state
    assert state.status == "error" and state.problem.kind == "preamble"


@needs_tectonic
def test_no_block_to_blame_is_the_last_change(tmp_path):
    # An environment left open: TeX stops at \end{document}, in no block.
    source = PAPER.replace("\\begin{equation}\na = \\frac{1}{\n\\end{equation}", "\\begin{itemize}")
    state = _run(source, tmp_path).state
    assert state.status == "error" and state.problem.kind == "change"


def test_a_compile_that_never_ends_is_stopped(monkeypatch, tmp_path):
    async def endless(source: str, build_dir: Path, **_) -> CompileResult:
        await asyncio.sleep(60)
        raise AssertionError

    monkeypatch.setattr(COMPILERS.get("tectonic"), "compile", endless)
    monkeypatch.setattr(preview_module, "TIME_LIMIT", 0.2)
    state = _run(PAPER, tmp_path).state
    assert state.status == "error" and state.problem.kind == "timeout"


def test_the_compiler_missing(monkeypatch, tmp_path):
    async def missing(source: str, build_dir: Path, **_) -> CompileResult:
        raise CompilerMissing("Tectonic was not found.")

    monkeypatch.setattr(COMPILERS.get("tectonic"), "compile", missing)
    state = _run(PAPER, tmp_path).state
    assert state.problem.kind == "missing" and "Tectonic" in state.problem.detail


def test_no_connection_on_the_first_download(monkeypatch, tmp_path):
    async def offline(source: str, build_dir: Path, **_) -> CompileResult:
        return CompileResult(False, None, 0.1, [], "error: failed to download bundle index")

    monkeypatch.setattr(COMPILERS.get("tectonic"), "compile", offline)
    state = _run(PAPER, tmp_path).state
    assert state.problem.kind == "network"


def test_fix_with_ai_guards():
    from sciribe.core.actions.fix_latex import clean_result, fix_note, needed_package

    before = "\\begin{equation}\na = \\frac{1}{2\n\\end{equation}"
    assert fix_note(before, before.replace("{2", "{2}")) == ""
    assert fix_note(before, before.replace("{2", "{3}")) == "It also changes 1 number: check it."
    assert "word" in fix_note("x = \\text{speed here}", "x = \\text{speed}")
    assert needed_package("NEEDS PACKAGE: amssymb") == "amssymb"
    assert needed_package("a = b") == ""
    assert clean_result("```latex\na = b\n```", "") == "a = b"
