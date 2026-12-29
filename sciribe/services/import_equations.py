"""Convert with AI (PLAN.md §7, Phase 11): the equations a PDF import kept as pictures,
written as LaTeX by a model that can see images. Each becomes an equation block and its
Import comment goes; an answer that isn't maths leaves the picture as it was."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable

from sciribe.core.ai.providers.base import Picture
from sciribe.core.document.model import Block, Comment, Document, new_id
from sciribe.core.io.import_base import AI_AUTHOR, Imported, now
from sciribe.core.latex.comments import comment_text, drop_comments
from sciribe.core.text import tx

See = Callable[[str, Picture], Awaitable[str]]  # the equation's text, its picture → LaTeX


def equation_pictures(document: Document) -> list[Block]:
    """The equations kept as pictures (their key eq:…)."""
    return [b for b in document.blocks if b.type == "image" and b.key.startswith("eq:") and b.asset]


def clean_latex(answer: str) -> str:
    """The model's LaTeX without fences, $ signs or an environment around it."""
    text = answer.strip()
    text = re.sub(r"^```[a-z]*\s*|\s*```$", "", text).strip()
    text = re.sub(r"^\$\$?|\$\$?$", "", text).strip()
    text = re.sub(r"^\\\[|\\\]$", "", text).strip()
    m = re.fullmatch(r"\\begin\{(equation|align|gather)\*?\}(.*)\\end\{\1\*?\}", text, re.S)
    if m:
        text = m.group(2).strip()
    if not text or len(text) > 2000 or "\\begin{document}" in text:
        return ""
    if not re.search(r"[=\\^_+<>]", text):
        return ""  # not maths
    return text


async def convert_equations(
    imported: Imported, see: See, progress: Callable[[int, int], None] | None = None
) -> int:
    """Each equation picture converted; how many were."""
    doc = imported.document
    pictures = equation_pictures(doc)
    done = 0
    for n, block in enumerate(pictures, start=1):
        if progress:
            progress(n, len(pictures))
        asset = doc.assets.get(block.asset.split("/", 1)[0])
        if asset is None:
            continue
        hint = getattr(block, "equation_text", "") or ""
        answer = await see(hint, Picture(asset.mime, asset.data, asset.name))
        latex = clean_latex(answer)
        if not latex:
            continue
        env = "align" if "\\\\" in latex or "&" in latex else "equation"
        new = Block("latex", source=f"\\begin{{{env}}}\n{latex}\n\\end{{{env}}}")
        at = doc.blocks.index(block)
        doc.blocks[at] = new
        _replace_comment(imported, block.id, at)
        done += 1
    return done


def _replace_comment(imported: Imported, block_id: str, at: int) -> None:
    """The picture's Import comment taken away; one by AI on the text before it."""
    doc = imported.document
    old = imported.check_comments.pop(block_id, None)
    if old:
        for b in doc.blocks:
            drop_comments(b, {old})
        doc.comments = [c for c in doc.comments if c.id != old]
    comment = Comment(new_id("c"), AI_AUTHOR, now(), tx("import.the_equation_after_this_was"))
    for i in range(at - 1, -1, -1):
        block = doc.blocks[i]
        for spans in block.span_lists():
            text = " ".join("".join(s.text for s in spans if not s.latex).split())
            if text and comment_text(block, comment.id, " ".join(text.split()[-4:])):
                doc.comments.append(comment)
                return
