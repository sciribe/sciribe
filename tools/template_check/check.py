"""Publishers' LaTeX templates through Sciribe's import (PLAN.md §12.1.171).

Each template is read, measured and tried with the sample paper, as *Change template ▸
From a template* does, and the result printed as a Markdown table row: the class, the
compiler, the measured layout, and whether the sample paper came out right (in the
template's usual form, a simpler one, or not).

    uv run python tools/template_check/check.py FOLDER_OR_FILES…

The templates aren't kept in the repository (their licences vary): download them to a
folder of your own; RESULTS.md lists where each came from.
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

from sciribe.core.template_import import FileProblem, extract, template_data
from sciribe.core.template_import.measure import apply_measured, class_preamble, measure
from sciribe.services.template_trial import form_text, trial


async def check(path: Path) -> str:
    start = time.monotonic()
    try:
        found = extract(path)
    except FileProblem as exc:
        return f"| {path.name} | | | | not read: {exc} | |"
    if not found.latex:
        return f"| {path.name} | | | | not LaTeX | |"
    cls = found.latex["class"]
    layout, compiler, result = await measure(found.latex, class_preamble(found.latex))
    apply_measured(found, layout, compiler)
    if layout is None:
        error = result.errors[0].message if result.errors else "no layout"
        return f"| {path.name} | {cls} | | | not measured: {error} | |"
    data = template_data(found, "Check", "Scientific") | {"key": "user-check"}
    data["latex"] = dict(found.latex)
    form, error = await trial(data)
    measured = (
        f"{layout.get('paper') or '?'}, {layout.get('columns')} col, "
        f"{layout.get('size_pt')} pt, {layout.get('font') or '?'}"
    )
    if form is None:
        outcome = f"**not right**: {error}"
    else:
        outcome = "right" + (f", with {form_text(form)}" if form else "")
    seconds = round(time.monotonic() - start)
    return f"| {path.name} | {cls} | {compiler} | {measured} | {outcome} | {seconds} s |"


async def main(paths: list[Path]) -> None:
    print("| File | Class | Compiler | Measured | Sample paper | Time |")
    print("|---|---|---|---|---|---|")
    for path in paths:
        print(await check(path), flush=True)


if __name__ == "__main__":
    given = [Path(a) for a in sys.argv[1:]]
    files = [f for g in given for f in (sorted(g.glob("*.zip")) if g.is_dir() else [g])]
    asyncio.run(main(files))
