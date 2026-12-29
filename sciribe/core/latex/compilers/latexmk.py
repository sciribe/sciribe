"""Compiles LaTeX with latexmk (Phase 7 step 7h): for a template whose class Tectonic
can't compile (shell-escape, a package it lacks), when TeX Live or MacTeX is installed.
XeLaTeX when the source uses fontspec (a font chosen in the template dialog), else
pdfLaTeX, as most publishers' classes expect."""

from __future__ import annotations

import asyncio
import shutil
import time
from pathlib import Path

from sciribe.config.bundle import hidden
from sciribe.core.text import tx

from .base import CompileError, CompileResult, CompilerMissing
from .tectonic import _forget_other_preamble, _last_lines, parse_errors


def find_latexmk(configured: str = "") -> str:
    path = configured or shutil.which("latexmk")
    if not path or not Path(path).is_file():
        raise CompilerMissing(tx("preview.needs_latexmk"))
    return path


class Latexmk:
    name = "latexmk"

    def find(self, configured: str = "") -> str:
        return find_latexmk(configured)

    async def compile(
        self,
        source: str,
        build_dir: Path,
        *,
        synctex: bool = False,
        draft: bool = False,
        program: str = "",
        files: dict[str, str | bytes] | None = None,
    ) -> CompileResult:
        build_dir.mkdir(parents=True, exist_ok=True)
        _forget_other_preamble(build_dir, source)
        (build_dir / "main.tex").write_text(source, encoding="utf-8")
        for name, content in (files or {}).items():
            target = build_dir / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                target.write_bytes(content)
            else:
                target.write_text(content, encoding="utf-8")
        pdf = build_dir / "main.pdf"
        pdf.unlink(missing_ok=True)
        engine = "-xelatex" if "{fontspec}" in source.split("\\begin{document}", 1)[0] else "-pdf"
        args = [find_latexmk(program), engine, "-interaction=nonstopmode", "-halt-on-error"]
        if synctex:
            args.append("-synctex=1")
        if draft:
            args.append("-e")
            args.append("$max_repeat=1")
        args.append("main.tex")
        started = time.perf_counter()
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=build_dir,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            **hidden(),
        )
        try:
            output, _ = await proc.communicate()
        except asyncio.CancelledError:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            raise
        seconds = time.perf_counter() - started
        text = output.decode("utf-8", "replace")
        log_file = build_dir / "main.log"
        log = log_file.read_text("utf-8", "replace") if log_file.exists() else text
        ok = proc.returncode == 0 and pdf.exists()
        errors = [] if ok else parse_errors(log) or [CompileError(_last_lines(text))]
        return CompileResult(ok, pdf if ok else None, seconds, errors, log)
