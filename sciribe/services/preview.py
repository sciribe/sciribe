"""Live PDF preview (PLAN.md §2.3).

- compiles about 1 s after the last change, never on every keystroke
- compiles the current text, in a temporary build folder, without saving
- a newer change cancels a compile that is still running (it would be out of date)
- keeps compiling while the panel is minimized, so the Word view's page
  breaks stay current; each PDF comes with its SyncTeX file and source
- records how long each compile took, for the Phase 0 measurements
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import shutil
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from sciribe.core.latex import problems
from sciribe.core.latex.compilers import (
    COMPILERS,
    CompileError,
    CompileResult,
    CompilerMissing,
    LatexCompiler,
    base,
)
from sciribe.core.latex.parser import split_source
from sciribe.core.latex.problems import LeftOut, Problem
from sciribe.core.latex.writer import cited_keys
from sciribe.core.text import tx

log = logging.getLogger(__name__)

TIME_LIMIT = base.TIME_LIMIT  # a compile that takes longer is stopped (step 9a)
# At most this many blocks are left out to get a PDF (step 9c).
MOST_LEFT_OUT = 3
# A block an export leaves out, commented out in the LaTeX with this before it.
LEFT_OUT_MARK = "% Sciribe left this block out: it can't be printed. % "

Status = Literal["idle", "empty", "waiting", "compiling", "ok", "error"]


@dataclass
class PreviewState:
    status: Status = "idle"
    version: int = 0  # increases with every successful compile
    pdf: Path | None = None
    synctex: Path | None = None  # SyncTeX for `pdf`
    source: str | None = None  # the LaTeX `pdf` was made from
    errors: list[CompileError] = field(default_factory=list)
    last_seconds: float | None = None
    stale: bool = False  # a newer change is waiting to be compiled
    # What went wrong, said simply (step 9a); with kind "block" the PDF is shown with
    # those blocks left out (9c).
    problem: Problem | None = None
    log: str = ""  # the last compile's raw log, for the Details panel (9b)
    warnings: dict[str, list[str]] = field(default_factory=dict)  # quiet hints (9f)


@dataclass
class Timing:
    when: float
    seconds: float
    ok: bool
    chars: int


class PreviewService:
    def __init__(
        self,
        debounce: float = 1.0,
        build_root: Path | None = None,
        tectonic: Callable[[], str] = lambda: "",
        compiler: LatexCompiler | None = None,
    ) -> None:
        self.debounce = debounce
        self._fixed = compiler  # tests give one; else the paper's template chooses
        # The compiler the paper's template needs (step 7h): Tectonic, or latexmk for a
        # template whose class Tectonic can't compile.
        self.compiler_key: Callable[[], str] = lambda: "tectonic"
        self.tectonic = tectonic  # the Tectonic path from Settings ("" = the installed one)
        # Files compiled beside the source (the paper's references.bib); the window's
        # session sets it to its document's (PLAN.md §3, step 1a).
        self.files: Callable[[], dict[str, str | bytes]] = dict
        # What the citations were last compiled against in full (the .bib and the keys
        # cited): one quick pass leaves new citations as [?], so a change compiles fully.
        self._cited: tuple | None = None
        # Turns the source into what is compiled, just before compiling (the citations
        # drawn in a style other than the template's, step 6a-2); and what else, besides
        # the source and files, changes the PDF (that style).
        self.prepare: Callable[[str], Awaitable[str]] | None = None
        self.key: Callable[[], object] = lambda: None
        self.root = build_root or Path(tempfile.mkdtemp(prefix="sciribe-preview-"))
        self.state = PreviewState()
        self.timings: list[Timing] = []
        self._source: str | None = None
        # The source and files last compiled: the same again needs no compile.
        self._compiled: tuple | None = None
        self._task: asyncio.Task | None = None
        self._listeners: list[Callable[[PreviewState], None]] = []

    # --- listeners -------------------------------------------------------
    def subscribe(self, listener: Callable[[PreviewState], None]) -> Callable[[], None]:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener) if listener in self._listeners else None

    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener(self.state)

    # --- requests --------------------------------------------------------
    def request(self, source: str, *, immediately: bool = False) -> None:
        """Ask for a preview of `source`. Earlier requests are dropped."""
        self._source = source
        if _has_no_text(source):
            # LaTeX makes no PDF from an empty body; say so instead of failing.
            if self._task and not self._task.done():
                self._task.cancel()
            self._compiled = None
            self.state.status = "empty"
            self.state.pdf = None
            self.state.synctex = None
            self.state.source = None
            self.state.errors = []
            self.state.problem = None
            self.state.warnings = {}
            self.state.stale = False
            self._notify()
            return
        compiled = (source, tuple(sorted(self.files().items())), self.key())
        if compiled == self._compiled and self.state.status in ("ok", "error"):
            return
        self.state.stale = True
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = asyncio.create_task(self._run(source, 0 if immediately else self.debounce))
        self.state.status = "waiting"
        self._notify()

    async def _run(self, source: str, delay: float) -> None:
        if delay:
            await asyncio.sleep(delay)
        self.state.status = "compiling"
        self._notify()
        build = self.root / "build"
        files = self.files()
        key = self.key()
        written = source
        if self.prepare:
            try:
                written = await self.prepare(source)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - compiled as it is rather than not at all
                written = source
        cited = (tuple(cited_keys(written)), tuple(sorted(files.items())))
        full = bool(cited[0]) and cited != self._cited
        options = {"synctex": True, "draft": not full, "files": files}
        try:
            result = await self._compile(written, build, **options)
        except CompilerMissing as exc:
            self._failed(Problem("missing", str(exc)), "")
            return
        except TimeoutError:
            self._compiled = (source, tuple(sorted(files.items())), key)
            self._failed(Problem("timeout", f"stopped after {TIME_LIMIT:.0f} s"), "")
            return
        self._compiled = (source, tuple(sorted(files.items())), key)
        raw = result.log
        problem: Problem | None = None
        if not result.ok:
            try:
                result, problem = await self._diagnose(written, result, build, options)
            except TimeoutError:
                result, problem = result, Problem("timeout", f"stopped after {TIME_LIMIT:.0f} s")
            except CompilerMissing as exc:
                result, problem = result, Problem("missing", str(exc))
            log.info("Preview problem: %s %s", problem.kind, problem.detail[:300])
        if full and result.ok:
            self._cited = cited
        elif not cited[0]:
            # Compiled without BibTeX (nothing cited, or the citations written out in
            # another style): its numbers are gone, so the next citations compile fully.
            self._cited = None
        self.timings.append(Timing(time.time(), result.seconds, result.ok, len(source)))
        self.state.last_seconds = result.seconds
        self.state.stale = self._source != source
        self.state.log = raw
        if result.ok and result.pdf:
            version = self.state.version + 1
            target = self.root / f"preview-{version}.pdf"
            shutil.copyfile(result.pdf, target)
            synctex = build / "main.synctex.gz"
            synctex_target = self.root / f"preview-{version}.synctex.gz"
            if synctex.exists():
                shutil.copyfile(synctex, synctex_target)
            with contextlib.suppress(OSError):
                (self.root / f"preview-{version - 2}.pdf").unlink(missing_ok=True)
                (self.root / f"preview-{version - 2}.synctex.gz").unlink(missing_ok=True)
            self.state.version = version
            self.state.pdf = target
            self.state.synctex = synctex_target if synctex.exists() else None
            # The blocks left out keep their lines, so the source's lines are the PDF's.
            self.state.source = source
            self.state.errors = []
            self.state.problem = problem
            self.state.status = "ok"
            bib = files.get("references.bib", "")
            # From the source: a style written out by `prepare` has no \cite left.
            self.state.warnings = problems.warnings(
                source, bib if isinstance(bib, str) else bib.decode("utf-8", "replace")
            )
        else:
            self.state.errors = result.errors
            self.state.problem = problem or Problem("unknown")
            self.state.status = "error"
        self._notify()

    def _failed(self, problem: Problem, raw: str) -> None:
        log.info("Preview problem: %s %s", problem.kind, problem.detail[:300])
        self.state.status = "error"
        self.state.problem = problem
        self.state.errors = [CompileError(problem.detail)]
        self.state.log = raw or problem.detail
        self._notify()

    async def _compile(self, source: str, build: Path, **options) -> CompileResult:
        return await asyncio.wait_for(
            self.compiler.compile(source, build, program=self._program(), **options),
            TIME_LIMIT,
        )

    async def _diagnose(
        self, source: str, result: CompileResult, build: Path, options: dict
    ) -> tuple[CompileResult, Problem]:
        """Why `source` didn't compile (step 9a); the result to show, with the broken
        blocks left out when that gives a PDF (9c)."""
        first = result.errors[0].message if result.errors else ""
        if not any(e.line for e in result.errors) and problems.is_network(result.log):
            return result, Problem("network", first or "no connection")
        trial, left = source, []
        current = result
        tries = 0
        while len(left) < MOST_LEFT_OUT and tries < 2 * MOST_LEFT_OUT:
            error = next((e for e in current.errors if e.line), None)
            if error is not None:
                chunk = problems.chunk_at(trial, error.line)
                candidates = [chunk] if chunk else []
            else:
                # No line (a runaway argument): the blocks from where TeX last was.
                line = problems.guessed_line(current.log) or 0
                candidates = [c for c in problems.body_chunks(trial) if c.last >= line][:3]
            candidates = [c for c in candidates if not c.text.startswith(problems.PLACEHOLDER)]
            if not candidates:
                break
            for chunk in candidates:
                tries += 1
                attempt = problems.without(trial, [chunk])
                tried = await self._compile(attempt, build, **options)
                message = error.message if error else first
                if tried.ok:
                    left.append(LeftOut(chunk.first, chunk.last, chunk.text, message))
                    return tried, Problem("block", first, left)
                if error is not None or _signature(tried) != _signature(current):
                    # The error moved on: this block was broken (another one is too).
                    left.append(LeftOut(chunk.first, chunk.last, chunk.text, message))
                    trial, current = attempt, tried
                    break
            else:
                break
        # No block to blame, or leaving blocks out didn't help: does the preamble compile
        # with an empty body?
        bare = await self._compile(
            problems.empty_body(source), build / "bare", draft=True, files=options["files"]
        )
        if not bare.ok:
            if problems.is_network(bare.log) and not any(e.line for e in bare.errors):
                return result, Problem("network", first)
            return result, Problem("preamble", first)
        return result, Problem("change", first)

    @property
    def compiler(self) -> LatexCompiler:
        if self._fixed is not None:
            return self._fixed
        key = self.compiler_key()
        return COMPILERS.get(key if key in COMPILERS else "tectonic")

    def _program(self) -> str:
        """The program's path from Settings: Tectonic's; latexmk's is found."""
        return self.tectonic() if self.compiler.name == "Tectonic" else ""

    async def breaks(self, before: str, after: str) -> list[CompileError]:
        """What goes wrong when `after` is compiled and `before` compiles (an AI result
        tested before it is applied, step 10b-4). Empty when `after` compiles, and when
        `before` fails too: a paper that didn't compile already can't blame the change.
        Compiled apart from the preview, which goes on as it was."""
        build = self.root / "check"
        files = self.files()
        try:
            result = await self._compile(after, build, draft=True, files=files)
            if result.ok:
                return []
            good = before == self.state.source and self.state.status == "ok"
            if not good:
                good = (await self._compile(before, build, draft=True, files=files)).ok
        except (CompilerMissing, TimeoutError):
            return []
        if not good:
            return []
        return result.errors or [CompileError(tx("preview.the_compiler_stopped"))]

    async def compiles(self, source: str) -> bool:
        """Whether `source` compiles (Fix with AI's result checked first, step 9d); apart
        from the preview, which goes on as it was."""
        try:
            result = await self._compile(source, self.root / "fix", draft=True, files=self.files())
        except (CompilerMissing, TimeoutError):
            return False
        return result.ok

    async def export_build(
        self, source: str, build: Path, files: dict[str, str | bytes]
    ) -> tuple[CompileResult, Problem | None, str]:
        """A full compile for an export (Phase 10), apart from the preview: the result,
        the problem when it didn't compile as it is, and the text compiled. Blocks that
        can't be printed are found as for the preview and commented out (their lines
        kept, each starting "% "), so the export still comes out."""
        options = {"synctex": True, "draft": False, "files": files}
        result = await self._compile(source, build, **options)
        if result.ok:
            return result, None, source
        _, problem = await self._diagnose(source, result, build, options)
        if problem.kind != "block":
            return result, problem, source
        lines = source.split("\n")
        for left in problem.left_out:
            lines[left.first - 1] = LEFT_OUT_MARK + lines[left.first - 1]
            for number in range(left.first + 1, left.last + 1):
                lines[number - 1] = "% " + lines[number - 1]
        text = "\n".join(lines)
        return await self._compile(text, build, **options), problem, text

    def pdf_path(self, version: int) -> Path | None:
        path = self.root / f"preview-{version}.pdf"
        return path if path.exists() else None

    def close(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
        shutil.rmtree(self.root, ignore_errors=True)


def _has_no_text(source: str) -> bool:
    """True if the body has nothing to print (LaTeX would make no PDF at all).
    Blank lines and page and column breaks alone print nothing."""
    parts = split_source(source)
    if parts is None:
        return False
    body = re.sub(r"\\scblank\b|\\clearpage\b|\\newpage\b", "", parts[1])
    return not body.strip()


def _signature(result: CompileResult) -> tuple:
    """What a failed compile said, to tell whether leaving a block out changed it."""
    return tuple((e.message, e.line) for e in result.errors[:2])
