"""Fills a Tectonic cache with what Sciribe's built-in templates need, for the installers
(PLAN.md Phase 12): previews of the built-in templates then work offline from the first
start. Run before PyInstaller:

    python packaging/seed_tectonic_cache.py TECTONIC_PATH OUT_DIR

Each built-in template compiles the test paper (self_test.test_paper), the general template once in
each font, and one extra paper loads the packages a pasted LaTeX block often uses."""

import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

EXTRAS = r"""\documentclass{article}
\usepackage{amsmath,amssymb,amsthm,mathtools,bm}
\usepackage{graphicx,booktabs,multirow,tabularx,longtable,array,threeparttable}
\usepackage{float,subcaption,wrapfig,multicol,enumitem,xspace,url,csquotes}
\usepackage{siunitx,tikz,pgfplots,listings,microtype,textcomp,lipsum}
\usepackage{algorithm,algpseudocode}
\usepackage{xcolor,soul,ulem,setspace,ragged2e,lastpage,fancyhdr,caption,orcidlink}
\usepackage[numbers]{natbib}
\usepackage{hyperref,cleveref}
\pgfplotsset{compat=1.18}
\begin{document}
\section{A}\label{s} See \cref{s}, \SI{3}{\metre}. \lipsum[1]
\begin{tikzpicture}\begin{axis}\addplot{x^2};\end{axis}\end{tikzpicture}
\begin{algorithm}\begin{algorithmic}\State $x \gets 1$\end{algorithmic}\end{algorithm}
\end{document}
"""

WARM_UP = r"""\documentclass{article}\begin{document}x\end{document}
"""

EXTRAS_2E = r"""\documentclass{article}
\usepackage[ruled]{algorithm2e}
\usepackage{algorithmic}
\begin{document}
\begin{algorithm}\KwIn{x}x\;\end{algorithm}
\end{document}
"""


async def _export(tectonic: str, template: str, font: str | None, work: Path) -> bool:
    from sciribe.services.export import ExportOptions, ExportService
    from sciribe.services.preview import PreviewService
    from sciribe.services.self_test import test_paper

    name = f"{template}-{font or 'default'}".replace(" ", "_")
    preview = PreviewService(build_root=work / name, tectonic=lambda: tectonic)
    service = ExportService(test_paper(template, font), preview)
    try:
        await service.pdf(work / f"{name}.pdf", ExportOptions(comments=True))
        return (work / f"{name}.pdf").exists()
    except Exception as e:  # noqa: BLE001 - reported, the seed goes on
        print(f"  {name}: {e}", file=sys.stderr)
        return False


def _raw(tectonic: str, source: str, work: Path, name: str) -> bool:
    folder = work / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "main.tex").write_text(source, encoding="utf-8")
    run = subprocess.run(
        [tectonic, "-X", "compile", "main.tex"], cwd=folder, capture_output=True, text=True
    )
    if run.returncode:
        print(run.stderr[-2000:], file=sys.stderr)
    return run.returncode == 0


def main() -> int:
    tectonic, out = sys.argv[1], Path(sys.argv[2]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["TECTONIC_CACHE_DIR"] = str(out)
    from sciribe.core.latex.templates import FONTS, TEMPLATES

    version = subprocess.run([tectonic, "--version"], capture_output=True, text=True).stdout
    failed: list[str] = []
    with tempfile.TemporaryDirectory(prefix="sciribe-seed-") as tmp:
        work = Path(tmp)
        # The first compile fills the empty cache's index and fonts (slow): before the
        # exports, which stop at 90 s.
        _raw(tectonic, WARM_UP, work, "warm-up")
        jobs = [(key, None) for key in TEMPLATES.keys()]
        jobs += [("article", font) for font in FONTS]
        for template, font in jobs:
            ok = asyncio.run(_export(tectonic, template, font, work))
            if not ok:  # once more: a slow download
                ok = asyncio.run(_export(tectonic, template, font, work))
            print(f"{'ok  ' if ok else 'FAIL'} {template} {font or ''}", flush=True)
            if not ok:
                failed.append(f"{template} {font or ''}")
        for name, source in (("extras", EXTRAS), ("extras-2e", EXTRAS_2E)):
            ok = _raw(tectonic, source, work, name)
            print(f"{'ok  ' if ok else 'FAIL'} {name}", flush=True)
            if not ok:
                failed.append(name)
    (out / "VERSION").write_text(f"{version.strip()} seeded\n", encoding="utf-8")
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"cache: {size / 1e6:.0f} MB in {out}")
    if failed:
        print("failed: " + ", ".join(failed), file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
