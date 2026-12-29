"""The LaTeX compiler interface (PLAN.md §7, §11.2)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

# A compile that takes longer is stopped (PLAN.md Phase 9 step 9a): a class or a block
# that loops would otherwise keep the computer busy.
TIME_LIMIT = 90.0


@dataclass
class CompileError:
    message: str
    line: int | None = None


@dataclass
class CompileResult:
    ok: bool
    pdf: Path | None
    seconds: float
    errors: list[CompileError] = field(default_factory=list)
    log: str = ""


class CompilerMissing(RuntimeError):
    pass


class LatexCompiler(Protocol):
    name: str

    def find(self, configured: str = "") -> str:
        """The program: the path set in Settings, else the one installed; raises
        CompilerMissing, worded for the user."""
        ...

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
        """Typeset `source` in build_dir, with `files` (name: text, e.g. the paper's
        references.bib) beside it; cancelling the task stops it."""
        ...
