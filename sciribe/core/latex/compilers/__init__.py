"""LaTeX compilers (PLAN.md §11.2), registered by key: Tectonic, and latexmk for a
template Tectonic can't compile (Phase 7 step 7h)."""

from sciribe.core.registry import Registry

from .base import CompileError, CompileResult, CompilerMissing, LatexCompiler
from .latexmk import Latexmk
from .tectonic import Tectonic

COMPILERS: Registry[LatexCompiler] = Registry("LaTeX compiler")
COMPILERS.register("tectonic", Tectonic())
COMPILERS.register("latexmk", Latexmk())

__all__ = ["COMPILERS", "CompileError", "CompileResult", "CompilerMissing", "LatexCompiler"]
