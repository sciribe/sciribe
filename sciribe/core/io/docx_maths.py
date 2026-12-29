"""Equations as Word's own maths (Office MathML, OMML) for the Word export (PLAN.md
§7.2, Phase 10 step 10c-3): LaTeX → MathML (latex2mathml) → OMML, Sciribe's own
converter (Microsoft's XSLT can't be shipped). What it can't read raises MathsError;
the equation then goes in as a picture of how it prints."""

from __future__ import annotations

import re
from dataclasses import dataclass

from latex2mathml.converter import convert
from lxml import etree

M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MML = "http://www.w3.org/1998/Math/MathML"
NS = {"m": M, "w": W}

# Big operators drawn as Word's n-ary (∑ with its limits above and below).
NARY = set("∑∏∐⋂⋃⨀⨁⨂⨄⨆∫∬∭∮∯∰")
# Function names upright (latex2mathml writes \sin as <mi>sin</mi>).
_UPRIGHT_MIN = 2


class MathsError(ValueError):
    """LaTeX the converter can't turn into Word maths."""


def _m(tag: str, **attrs: str) -> etree._Element:
    el = etree.Element(f"{{{M}}}{tag}")
    for k, v in attrs.items():
        el.set(f"{{{M}}}{k}", v)
    return el


def _sub(parent: etree._Element, tag: str, **attrs: str) -> etree._Element:
    el = _m(tag, **attrs)
    parent.append(el)
    return el


def _run(text: str, *, plain: bool = False) -> etree._Element:
    r = _m("r")
    if plain:
        rpr = _sub(r, "rPr")
        _sub(rpr, "sty", val="p")
    t = _sub(r, "t")
    t.text = text
    if text != text.strip():
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return r


def _local(el: etree._Element) -> str:
    return etree.QName(el).localname


def _children(el: etree._Element) -> list[etree._Element]:
    return [c for c in el if isinstance(c.tag, str)]


def _into(target: etree._Element, nodes: list[etree._Element]) -> etree._Element:
    for n in nodes:
        target.append(n)
    return target


def _arg(el: etree._Element, tag: str, node: etree._Element) -> etree._Element:
    """An OMML argument (<m:e>, <m:num>…) holding `node` converted."""
    return _into(_m(tag), _convert(node))


def _text(el: etree._Element) -> str:
    return "".join(el.itertext())


def _is_fence(el: etree._Element, form: str) -> bool:
    return _local(el) == "mo" and el.get("fence") == "true" and el.get("form") == form


def _convert(el: etree._Element) -> list[etree._Element]:
    """OMML for a MathML element (a list: an mrow gives several)."""
    name = _local(el)
    kids = _children(el)
    if name in ("math", "mrow", "mstyle", "mpadded", "semantics", "mphantom", "menclose"):
        if name == "mphantom":
            return []
        if len(kids) >= 2 and _is_fence(kids[0], "prefix") and _is_fence(kids[-1], "postfix"):
            d = _m("d")
            dpr = _sub(d, "dPr")
            _sub(dpr, "begChr", val=_text(kids[0]) or "")
            _sub(dpr, "endChr", val=_text(kids[-1]) or "")
            e = _sub(d, "e")
            for k in kids[1:-1]:
                _into(e, _convert(k))
            return [d]
        out: list[etree._Element] = []
        i = 0
        while i < len(kids):
            k = kids[i]
            nary = _nary(k, kids[i + 1] if i + 1 < len(kids) else None)
            if nary is not None:
                out.append(nary)
                i += 2
                continue
            out += _convert(k)
            i += 1
        return out
    if name == "annotation" or name == "annotation-xml":
        return []
    if name == "mi":
        text = _text(el)
        plain = len(text) >= _UPRIGHT_MIN or el.get("mathvariant") == "normal"
        return [_run(text, plain=plain)]
    if name in ("mn", "mo"):
        return [_run(_text(el))]
    if name in ("mtext", "ms"):
        return [_run(_text(el).replace("\u00a0", " "), plain=True)]
    if name == "mspace":
        return [_run(" ")]
    if name == "mfrac":
        _need(kids, 2, name)
        f = _m("f")
        if el.get("linethickness") in ("0", "0px", "0pt"):
            fpr = _sub(f, "fPr")
            _sub(fpr, "type", val="noBar")
        f.append(_arg(f, "num", kids[0]))
        f.append(_arg(f, "den", kids[1]))
        return [f]
    if name in ("msup", "msub"):
        _need(kids, 2, name)
        tag = "sSup" if name == "msup" else "sSub"
        s = _m(tag)
        s.append(_arg(s, "e", kids[0]))
        s.append(_arg(s, "sup" if name == "msup" else "sub", kids[1]))
        return [s]
    if name == "msubsup":
        _need(kids, 3, name)
        s = _m("sSubSup")
        s.append(_arg(s, "e", kids[0]))
        s.append(_arg(s, "sub", kids[1]))
        s.append(_arg(s, "sup", kids[2]))
        return [s]
    if name in ("msqrt", "mroot"):
        r = _m("rad")
        if name == "msqrt":
            rpr = _sub(r, "radPr")
            _sub(rpr, "degHide", val="1")
            _sub(r, "deg")
            e = _sub(r, "e")
            for k in kids:
                _into(e, _convert(k))
        else:
            _need(kids, 2, name)
            r.append(_arg(r, "deg", kids[1]))
            r.append(_arg(r, "e", kids[0]))
        return [r]
    if name in ("mover", "munder"):
        _need(kids, 2, name)
        mark = _text(kids[1])
        if name == "mover" and (el.get("accent") == "true" or kids[1].get("accent") == "true"):
            if mark in ("‾", "―", "¯", "_"):
                bar = _m("bar")
                bpr = _sub(bar, "barPr")
                _sub(bpr, "pos", val="top")
                bar.append(_arg(bar, "e", kids[0]))
                return [bar]
            acc = _m("acc")
            apr = _sub(acc, "accPr")
            _sub(apr, "chr", val=mark)
            acc.append(_arg(acc, "e", kids[0]))
            return [acc]
        tag = "limUpp" if name == "mover" else "limLow"
        lim = _m(tag)
        lim.append(_arg(lim, "e", kids[0]))
        lim.append(_arg(lim, "lim", kids[1]))
        return [lim]
    if name == "munderover":
        _need(kids, 3, name)
        low = _m("limLow")
        low.append(_arg(low, "e", kids[0]))
        low.append(_arg(low, "lim", kids[1]))
        upp = _m("limUpp")
        e = _sub(upp, "e")
        e.append(low)
        upp.append(_arg(upp, "lim", kids[2]))
        return [upp]
    if name == "mtable":
        matrix = _m("m")
        for row in kids:
            if _local(row) not in ("mtr", "mlabeledtr"):
                raise MathsError(f"unexpected {_local(row)} in a table")
            mr = _sub(matrix, "mr")
            for cell in _children(row):
                e = _sub(mr, "e")
                for k in _children(cell) if _local(cell) == "mtd" else [cell]:
                    _into(e, _convert(k))
        return [matrix]
    if name == "mfenced":
        d = _m("d")
        dpr = _sub(d, "dPr")
        _sub(dpr, "begChr", val=el.get("open", "("))
        _sub(dpr, "endChr", val=el.get("close", ")"))
        for k in kids:
            d.append(_arg(d, "e", k))
        return [d]
    if name == "merror":
        raise MathsError(_text(el))
    raise MathsError(f"unknown MathML element {name}")


def _nary(op: etree._Element, body: etree._Element | None) -> etree._Element | None:
    """∑_{i=1}^{n} x as Word's n-ary: the operator, its limits and what follows."""
    name = _local(op)
    if name not in ("msubsup", "msub", "msup", "munderover", "munder", "mover"):
        return None
    kids = _children(op)
    if not kids or _local(kids[0]) != "mo" or _text(kids[0]) not in NARY or body is None:
        return None
    n = _m("nary")
    npr = _sub(n, "naryPr")
    _sub(npr, "chr", val=_text(kids[0]))
    if name in ("munderover", "munder", "mover") and _text(kids[0]) in "∑∏∐⋂⋃":
        _sub(npr, "limLoc", val="undOvr")
    lower = kids[1] if name in ("msubsup", "msub", "munderover", "munder") else None
    upper = (
        kids[2]
        if name in ("msubsup", "munderover")
        else (kids[1] if name in ("msup", "mover") else None)
    )
    if lower is None:
        _sub(npr, "subHide", val="1")
    if upper is None:
        _sub(npr, "supHide", val="1")
    n.append(_arg(n, "sub", lower) if lower is not None else _m("sub"))
    n.append(_arg(n, "sup", upper) if upper is not None else _m("sup"))
    n.append(_arg(n, "e", body))
    return n


def _need(kids: list, count: int, name: str) -> None:
    if len(kids) < count:
        raise MathsError(f"{name} with {len(kids)} parts")


# ------------------------------------------------------------------ LaTeX side
_LABEL = re.compile(r"\\label\{([^{}]*)\}")
_NONUMBER = re.compile(r"\\(?:nonumber|notag)\b")
_ENV = re.compile(r"\\begin\{(\w+\*?)\}(.*)\\end\{\1\}\s*$", re.S)
# Environments whose lines are each a numbered equation (unless starred).
_LINES = {"align", "gather", "multline", "flalign", "eqnarray"}


@dataclass(frozen=True)
class EquationLine:
    latex: str
    numbered: bool
    label: str = ""


def equation_lines(source: str) -> list[EquationLine] | None:
    """A display equation's lines, each with whether it is numbered and its key; None
    for a LaTeX block that isn't a display equation."""
    text = source.strip()
    if text.startswith("\\[") and text.endswith("\\]"):
        return [EquationLine(text[2:-2].strip(), False)]
    if text.startswith("$$") and text.endswith("$$") and len(text) > 4:
        return [EquationLine(text[2:-2].strip(), False)]
    m = _ENV.match(text)
    if not m:
        return None
    env, body = m.group(1), m.group(2)
    base = env.rstrip("*")
    starred = env.endswith("*")
    if base in ("equation", "displaymath"):
        label = _LABEL.search(body)
        numbered = not starred and base == "equation" and not _NONUMBER.search(body)
        inner = _NONUMBER.sub("", _LABEL.sub("", body)).strip()
        inner = re.sub(
            r"\\begin\{(aligned|split|gathered)\}|\\end\{(aligned|split|gathered)\}", "", inner
        )
        if "\\\\" in inner:
            # One number for lines aligned inside: kept as lines in one equation.
            parts = [p.replace("&", "").strip() for p in inner.split("\\\\") if p.strip()]
            inner = " \\\\ ".join(parts)
            inner = "\\begin{matrix}" + inner + "\\end{matrix}"
        return [EquationLine(inner.replace("&", ""), numbered, label.group(1) if label else "")]
    if base in _LINES:
        out = []
        for part in body.split("\\\\"):
            if not part.strip():
                continue
            label = _LABEL.search(part)
            numbered = not starred and not _NONUMBER.search(part)
            if base == "multline":
                numbered = False
            inner = _NONUMBER.sub("", _LABEL.sub("", part)).replace("&", "").strip()
            out.append(EquationLine(inner, numbered, label.group(1) if label else ""))
        if base == "multline" and out and not starred:
            last = out[-1]
            out[-1] = EquationLine(last.latex, True, last.label)
        return out
    return None


def omml(latex: str) -> etree._Element:
    """<m:oMath> for one piece of maths (no $ or environment around it)."""
    latex = latex.strip()
    if not latex:
        raise MathsError("empty")
    try:
        mathml = convert(latex)
    except Exception as exc:  # latex2mathml's own errors, many kinds
        raise MathsError(str(exc)) from exc
    root = etree.fromstring(mathml.encode("utf-8"))
    math = _m("oMath")
    _into(math, _convert(root))
    if not len(math):
        raise MathsError("nothing to show")
    return math
