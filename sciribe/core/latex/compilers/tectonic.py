"""Compiles LaTeX with Tectonic (PLAN.md §7). Cancelling the task stops the compile."""

from __future__ import annotations

import asyncio
import hashlib
import re
import shutil
import time
from pathlib import Path

from sciribe.config.bundle import bundled_program, hidden, tectonic_env
from sciribe.core.text import tx

from .base import CompileError, CompileResult, CompilerMissing


def find_tectonic(configured: str = "") -> str:
    """The tectonic program: the path set in Settings, else the one bundled with the
    installed app, else the one installed on the computer."""
    if configured:
        if not Path(configured).is_file():
            raise CompilerMissing(
                f"Tectonic, which makes the preview, wasn't found at {configured}."
            )
        return configured
    path = bundled_program("tectonic") or shutil.which("tectonic")
    if not path:
        raise CompilerMissing(
            "Tectonic, which makes the preview, wasn't found. "
            "Install it (macOS: brew install tectonic) and restart Sciribe."
        )
    return path


async def compile_latex(
    source: str,
    build_dir: Path,
    *,
    synctex: bool = False,
    draft: bool = False,
    tectonic: str = "",
    files: dict[str, str | bytes] | None = None,
) -> CompileResult:
    """Write `source` to build_dir/main.tex and typeset it.

    `draft` is for the live preview: one TeX pass, reusing the previous run's
    .aux file, so cross-references settle one update later. Export uses full passes.
    """
    build_dir.mkdir(parents=True, exist_ok=True)
    _forget_other_preamble(build_dir, source)
    (build_dir / "main.tex").write_text(source, encoding="utf-8")
    for name, content in (files or {}).items():  # references.bib, assets/…, beside main.tex
        target = build_dir / name
        # A template's class files may sit in folders (Elsevier's doc/rvdtx.sty).
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            # An asset never changes under its id: written once.
            if not target.exists() or target.stat().st_size != len(content):
                target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")
    pdf = build_dir / "main.pdf"
    pdf.unlink(missing_ok=True)
    # The .aux and .bbl are kept in build_dir, full compiles' too: a quick pass reads
    # them, so citations and cross-references a full compile settled stay settled.
    args = [find_tectonic(tectonic), "main.tex", "--keep-logs", "--keep-intermediates"]
    args += ["--chatter", "minimal"]
    if synctex:
        args.append("--synctex")
    if draft:
        args += ["--reruns", "0"]
    env = await asyncio.to_thread(tectonic_env)  # the bundled TeX files, once copied
    started = time.perf_counter()
    proc = await asyncio.create_subprocess_exec(
        *args,
        cwd=build_dir,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=env,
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


_INTERMEDIATES = (".aux", ".bbl", ".blg", ".out", ".toc", ".lof", ".lot", ".nav", ".snm")


def _forget_other_preamble(build_dir: Path, source: str) -> None:
    """A changed preamble (another template, its class or packages) starts without the
    previous run's .aux and .bbl: they hold the old class's commands (elsarticle's
    \\emailauthor, say) that the new one doesn't define."""
    preamble = source.split("\\begin{document}", 1)[0]
    digest = hashlib.sha256(preamble.encode()).hexdigest()
    stamp = build_dir / "preamble.sha256"
    if stamp.exists() and stamp.read_text().strip() == digest:
        return
    for path in build_dir.iterdir():
        if path.is_file() and path.suffix in _INTERMEDIATES:
            path.unlink(missing_ok=True)
    stamp.write_text(digest)


def parse_errors(log: str) -> list[CompileError]:
    """TeX errors start with '!' and are followed by 'l.<line>'."""
    errors: list[CompileError] = []
    lines = log.splitlines()
    for i, line in enumerate(lines):
        if not line.startswith("! "):
            continue
        number = None
        for follow in lines[i + 1 : i + 12]:
            m = re.match(r"l\.(\d+)", follow)
            if m:
                number = int(m.group(1))
                break
        errors.append(CompileError(line[2:].strip(), number))
    return errors


def _last_lines(text: str, count: int = 6) -> str:
    return "\n".join(text.strip().splitlines()[-count:]) or tx("preview.tectonic_no_message")


class Tectonic:
    """Tectonic as a registered compiler (PLAN.md §11.2)."""

    name = "Tectonic"

    def find(self, configured: str = "") -> str:
        return find_tectonic(configured)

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
        return await compile_latex(
            source, build_dir, synctex=synctex, draft=draft, tectonic=program, files=files
        )
