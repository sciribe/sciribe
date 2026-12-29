"""Word's equations (OMML) read as LaTeX (PLAN.md §7, Phase 11 step 11b): the
structures Word's equation editor makes (fractions, scripts, roots, brackets, sums and
integrals, accents, functions, matrices, equation arrays), its symbols as LaTeX's
commands. The reverse of docx_maths.py."""

from __future__ import annotations

from lxml import etree

M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _m(tag: str) -> str:
    return f"{{{M}}}{tag}"


SYMBOLS = {
    "α": "\\alpha", "β": "\\beta", "γ": "\\gamma", "δ": "\\delta", "ε": "\\epsilon",
    "ϵ": "\\epsilon", "ζ": "\\zeta", "η": "\\eta", "θ": "\\theta", "ϑ": "\\vartheta",
    "ι": "\\iota", "κ": "\\kappa", "λ": "\\lambda", "μ": "\\mu", "ν": "\\nu", "ξ": "\\xi",
    "π": "\\pi", "ϖ": "\\varpi", "ρ": "\\rho", "ϱ": "\\varrho", "σ": "\\sigma",
    "ς": "\\varsigma", "τ": "\\tau", "υ": "\\upsilon", "φ": "\\phi", "ϕ": "\\phi",
    "χ": "\\chi", "ψ": "\\psi", "ω": "\\omega", "Γ": "\\Gamma", "Δ": "\\Delta",
    "Θ": "\\Theta", "Λ": "\\Lambda", "Ξ": "\\Xi", "Π": "\\Pi", "Σ": "\\Sigma",
    "Υ": "\\Upsilon", "Φ": "\\Phi", "Ψ": "\\Psi", "Ω": "\\Omega",
    "≤": "\\leq", "≥": "\\geq", "≠": "\\neq", "≈": "\\approx", "×": "\\times",
    "·": "\\cdot", "⋅": "\\cdot", "∞": "\\infty", "∂": "\\partial", "∇": "\\nabla",
    "∈": "\\in", "∉": "\\notin", "⊂": "\\subset", "⊆": "\\subseteq", "⊃": "\\supset",
    "⊇": "\\supseteq", "∪": "\\cup", "∩": "\\cap", "→": "\\rightarrow", "←": "\\leftarrow",
    "↔": "\\leftrightarrow", "⇒": "\\Rightarrow", "⇐": "\\Leftarrow", "⇔": "\\Leftrightarrow",
    "∀": "\\forall", "∃": "\\exists", "±": "\\pm", "∓": "\\mp", "…": "\\ldots",
    "⋯": "\\cdots", "∝": "\\propto", "∼": "\\sim", "≡": "\\equiv", "′": "'", "∅": "\\emptyset",
    "∧": "\\wedge", "∨": "\\vee", "¬": "\\neg", "⊕": "\\oplus", "⊗": "\\otimes", "∘": "\\circ",
    "√": "\\surd", "ℝ": "\\mathbb{R}", "ℕ": "\\mathbb{N}", "ℤ": "\\mathbb{Z}",
    "ℚ": "\\mathbb{Q}", "ℂ": "\\mathbb{C}", "ℓ": "\\ell", "ħ": "\\hbar", "−": "-",
    "∗": "\\ast", "÷": "\\div", "⟨": "\\langle", "⟩": "\\rangle", "‖": "\\|", "∣": "\\mid",
    "≪": "\\ll", "≫": "\\gg", "≅": "\\cong", "≃": "\\simeq", "⊥": "\\perp", "∥": "\\parallel",
    "↦": "\\mapsto", "⌊": "\\lfloor", "⌋": "\\rfloor", "⌈": "\\lceil", "⌉": "\\rceil",
    "{": "\\{", "}": "\\}", "%": "\\%", "#": "\\#", "&": "\\&",
}  # fmt: skip
NARY = {"∑": "\\sum", "∏": "\\prod", "∫": "\\int", "∬": "\\iint", "∭": "\\iiint",
        "∮": "\\oint", "⋃": "\\bigcup", "⋂": "\\bigcap", "∐": "\\coprod"}  # fmt: skip
ACCENTS = {"̂": "\\hat", "̃": "\\tilde", "̄": "\\bar", "̇": "\\dot", "̈": "\\ddot",
           "⃗": "\\vec", "̌": "\\check", "́": "\\acute", "̀": "\\grave", "̆": "\\breve",
           "^": "\\hat", "~": "\\tilde", "→": "\\vec"}  # fmt: skip
FUNCTIONS = {"sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "exp", "lim", "max",
             "min", "sup", "inf", "det", "arg", "sinh", "cosh", "tanh", "arcsin", "arccos",
             "arctan", "deg", "dim", "ker", "gcd", "Pr"}  # fmt: skip
BRACKETS = {"(": "(", ")": ")", "[": "[", "]": "]", "{": "\\{", "}": "\\}", "|": "|",
            "‖": "\\|", "⟨": "\\langle", "⟩": "\\rangle", "⌊": "\\lfloor", "⌋": "\\rfloor",
            "⌈": "\\lceil", "⌉": "\\rceil", "": "."}  # fmt: skip


def _val(el: etree._Element | None, tag: str, default: str = "") -> str:
    if el is None:
        return default
    found = el.find(_m(tag))
    if found is None:
        return default
    return found.get(_m("val"), default)


def _text(text: str, plain: bool = False) -> str:
    if plain:
        return "\\text{" + text.replace("\\", "\\textbackslash ") + "}"
    out = []
    for ch in text:
        latex = SYMBOLS.get(ch) or NARY.get(ch)
        if latex:
            out.append(latex + (" " if latex[-1].isalpha() else ""))
        else:
            out.append(ch)
    return "".join(out)


def _group(latex: str) -> str:
    latex = latex.strip()
    return latex if len(latex) == 1 else "{" + latex + "}"


def convert(el: etree._Element) -> str:
    """An OMML element (m:oMath, or any part of one) as LaTeX."""
    return "".join(_one(child) for child in el).strip()


def _part(el: etree._Element, tag: str) -> str:
    found = el.find(_m(tag))
    return convert(found) if found is not None else ""


def _one(el: etree._Element) -> str:  # noqa: PLR0911, C901 - one case per structure
    tag = etree.QName(el).localname if isinstance(el.tag, str) else ""
    if tag == "r":
        rpr = el.find(_m("rPr"))
        plain = rpr is not None and rpr.find(_m("nor")) is not None
        text = "".join(t.text or "" for t in el.iter(_m("t")))
        if not plain and rpr is not None and _val(rpr, "sty") == "p" and len(text) > 1:
            return f"\\mathrm{{{text}}}" if text not in FUNCTIONS else f"\\{text} "
        return _text(text, plain)
    if tag == "f":
        kind = _val(el.find(_m("fPr")), "type")
        num, den = _part(el, "num"), _part(el, "den")
        if kind == "lin":
            return f"{_group(num)}/{_group(den)}"
        if kind == "noBar":
            return f"\\genfrac{{}}{{}}{{0pt}}{{}}{{{num}}}{{{den}}}"
        return f"\\frac{{{num}}}{{{den}}}"
    if tag == "sSup":
        return f"{_group(_part(el, 'e'))}^{_group(_part(el, 'sup'))}"
    if tag == "sSub":
        return f"{_group(_part(el, 'e'))}_{_group(_part(el, 'sub'))}"
    if tag == "sSubSup":
        base = _group(_part(el, "e"))
        return f"{base}_{_group(_part(el, 'sub'))}^{_group(_part(el, 'sup'))}"
    if tag == "sPre":
        return f"{{}}_{_group(_part(el, 'sub'))}^{_group(_part(el, 'sup'))}{_part(el, 'e')}"
    if tag == "rad":
        degree = _part(el, "deg")
        hidden = _val(el.find(_m("radPr")), "degHide") in ("1", "on", "true")
        inner = _part(el, "e")
        return f"\\sqrt[{degree}]{{{inner}}}" if degree and not hidden else f"\\sqrt{{{inner}}}"
    if tag == "d":
        pr = el.find(_m("dPr"))
        begin = _val(pr, "begChr", "(")
        end = _val(pr, "endChr", ")")
        sep = _val(pr, "sepChr", "|")
        parts = [convert(e) for e in el.findall(_m("e"))]
        inner = f" {_text(sep)} ".join(parts) if sep != "," else ", ".join(parts)
        left = BRACKETS.get(begin, _text(begin))
        right = BRACKETS.get(end, _text(end))
        return f"\\left{left}{inner}\\right{right}"
    if tag == "nary":
        pr = el.find(_m("naryPr"))
        symbol = _val(pr, "chr", "∫")
        command = NARY.get(symbol, _text(symbol))
        sub, sup = _part(el, "sub"), _part(el, "sup")
        out = command
        if sub and _val(pr, "subHide") not in ("1", "on"):
            out += f"_{_group(sub)}"
        if sup and _val(pr, "supHide") not in ("1", "on"):
            out += f"^{_group(sup)}"
        return out + " " + _part(el, "e")
    if tag == "acc":
        symbol = _val(el.find(_m("accPr")), "chr", "̂")
        accent = ACCENTS.get(symbol, "\\hat")
        return f"{accent}{{{_part(el, 'e')}}}"
    if tag == "bar":
        under = _val(el.find(_m("barPr")), "pos") == "bot"
        return f"\\{'underline' if under else 'overline'}{{{_part(el, 'e')}}}"
    if tag == "groupChr":
        pr = el.find(_m("groupChrPr"))
        top = _val(pr, "pos") == "top"
        return f"\\{'overbrace' if top else 'underbrace'}{{{_part(el, 'e')}}}"
    if tag in ("limLow", "limUpp"):
        base, limit = _part(el, "e"), _part(el, "lim")
        if base.strip() in ("lim", "\\lim", "\\max", "\\min", "max", "min", "sup", "inf"):
            name = base.strip().lstrip("\\")
            return f"\\{name}_{_group(limit)} " if tag == "limLow" else f"\\{name}^{_group(limit)}"
        command = "underset" if tag == "limLow" else "overset"
        return f"\\{command}{{{limit}}}{{{base}}}"
    if tag == "func":
        name = _part(el, "fName").strip()
        if name.startswith("\\mathrm{") and name[8:-1] in FUNCTIONS:
            name = "\\" + name[8:-1]
        elif name in FUNCTIONS:
            name = "\\" + name
        return f"{name}{{{_part(el, 'e')}}}"
    if tag == "m":
        rows = []
        for row in el.findall(_m("mr")):
            rows.append(" & ".join(convert(e) for e in row.findall(_m("e"))))
        return "\\begin{matrix}" + " \\\\ ".join(rows) + "\\end{matrix}"
    if tag == "eqArr":
        rows = [convert(e) for e in el.findall(_m("e"))]
        return (
            "\\begin{aligned}"
            + " \\\\ ".join(r.replace("&", "&") for r in rows)
            + ("\\end{aligned}")
        )
    if tag in ("box", "borderBox", "phant", "e", "num", "den", "sub", "sup", "lim", "fName",
               "deg", "oMath"):  # fmt: skip
        return convert(el)
    if tag in ("oMathPara",):
        return " \\\\ ".join(convert(m) for m in el.findall(_m("oMath")))
    if tag.endswith("Pr") or tag in ("ctrlPr", "argPr"):
        return ""
    # A Word run inside the maths (w:r): its text.
    if etree.QName(el).namespace == W:
        return "".join(t.text or "" for t in el.iter(f"{{{W}}}t"))
    return convert(el)
