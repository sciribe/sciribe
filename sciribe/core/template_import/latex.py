"""A LaTeX template read (step 7h): a publisher's .zip, a .cls, or a .tex. The class,
its options and the preamble are read exactly; the class's files are kept, so the PDF is
made with them; its .bst is the paper's own (the old step 6b-2)."""

from __future__ import annotations

import base64
import re
import zipfile
from pathlib import Path, PurePosixPath

from sciribe.core.text import tx

from .extracted import Extracted, FileProblem, words

# The class's own files, kept as text, and pictures it may print (a logo), kept as data.
TEXT_FILES = (
    ".cls", ".sty", ".bst", ".clo", ".cfg", ".def", ".fd", ".bbx", ".cbx", ".dbx", ".lbx",
    ".ldf", ".tex",
)  # fmt: skip
PICTURE_FILES = (".png", ".jpg", ".jpeg", ".pdf", ".eps")
MOST_KEPT = 8 * 1024 * 1024  # the class's files kept, all together
MOST_PICTURES = 2 * 1024 * 1024
# What a sample .tex's preamble says about the paper itself, not the template: dropped.
CONTENT_COMMANDS = (
    "title", "author", "date", "affil", "affiliation", "address", "email", "institute",
    "thanks", "orcid", "orcidID", "keywords", "subtitle", "titlerunning", "authorrunning",
    "markboth", "IEEEauthorblockN", "IEEEauthorblockA", "corres", "corresp", "authornote",
    "maketitle", "graphicspath", "bibliography", "addbibresource",
    # MDPI's, set in the preamble: the paper's own text.
    "Title", "TitleCitation", "Author", "AuthorNames", "AuthorCitation", "abstract",
    "keyword", "firstnote", "secondnote", "thirdnote", "simplesumm",
)  # fmt: skip
# Packages Sciribe loads with options of its own: a template's line would clash.
SCIRIBE_OWN = ("babel", "ulem", "hyperref", "fontspec", "inputenc")
# A .bst Sciribe knows, and its citation style (the Word view's; the PDF uses the .bst).
KNOWN_BST = {
    "IEEEtran": "ieee",
    "ieeetr": "ieee",
    "plain": "ieee",
    "unsrt": "ieee",
    "abbrv": "ieee",
    "splncs04": "springer-lecture-notes-in-computer-science",
    "ACM-Reference-Format": "association-for-computing-machinery",
    "elsarticle-num": "elsevier-with-titles",
    "elsarticle-num-names": "elsevier-with-titles",
    "elsarticle-harv": "elsevier-harvard",
    "plainnat": "apa",
    "apalike": "apa",
    "apacite": "apa",
    "spbasic": "springer-basic-author-date",
    "spmpsci": "springer-basic-brackets",
    "sn-mathphys-num": "springer-basic-brackets",
    "sn-basic": "springer-basic-author-date",
    "mdpi": "multidisciplinary-digital-publishing-institute",
    "naturemag": "nature",
    "vancouver": "nlm-citation-sequence",
}
PAPER_OPTIONS = {"a4paper": "A4", "letterpaper": "Letter"}
COLUMN_OPTIONS = {"onecolumn": 1, "twocolumn": 2}


def read_latex(path: Path) -> Extracted:
    suffix = path.suffix.lower()
    files: dict[str, str] = {}
    pictures: dict[str, bytes] = {}
    readme = ""
    if suffix == ".zip":
        files, pictures, readme = _from_zip(path)
    else:
        files[path.name] = _text(path.read_bytes())
    return read_latex_files(path.name, files, pictures, readme)


def read_latex_files(
    source_name: str,
    files: dict[str, str],
    pictures: dict[str, bytes],
    readme: str = "",
    main: str | None = None,
) -> Extracted:
    """A template read from a LaTeX project's files (a paper's too, Phase 11): its
    text files by path, its pictures, a readme; `main` the document, else found."""
    found = Extracted("latex", source_name)
    files = dict(files)
    main = main if main in files else _main_tex(files)
    if main is None:
        classes = [n for n in files if n.endswith(".cls")]
        if not classes:
            raise FileProblem(tx("template_import.there_is_no_latex_class"))
        cls = PurePosixPath(classes[0]).with_suffix("").as_posix()
        source = f"\\documentclass{{{cls}}}\n\\begin{{document}}\n\\end{{document}}\n"
        found.notes.append(f"The class {cls}, without a sample document.")
    else:
        source = files[main]
    body = _no_comments(source)
    m = re.search(r"\\documentclass\s*(?:\[([^\]]*)\])?\s*\{([^}]+)\}", body)
    if not m:
        raise FileProblem(tx("template_import.no_documentclass"))
    cls = m.group(2).strip()
    options = [o.strip() for o in (m.group(1) or "").split(",") if o.strip()]
    kept: list[str] = []
    for option in options:
        if option in PAPER_OPTIONS:
            found.values["paper"] = PAPER_OPTIONS[option]
        elif option in COLUMN_OPTIONS:
            found.values["columns"] = COLUMN_OPTIONS[option]
        elif re.fullmatch(r"\d+pt", option):
            found.values["size_pt"] = int(option[:-2])
        else:
            kept.append(option)
    start = body.find("\\begin{document}")
    preamble = body[m.end() : start if start >= 0 else len(body)]
    document = body[start:] if start >= 0 else ""
    if main is not None and main in files:
        files.pop(main)  # the sample itself isn't needed to compile a paper
    found.base = _base_for(cls, kept)
    if found.base:
        from sciribe.core.latex.templates import get_template

        own = set(get_template(found.base).class_options)
        kept = [o for o in kept if o not in own]
    bst = _command_arg(body, "bibliographystyle")
    # .tex files the preamble or the class's files read in (MDPI's journalnames.tex).
    code = "\n".join(t for n, t in files.items() if n.lower().endswith((".cls", ".sty")))
    files = {
        n: t
        for n, t in files.items()
        if not n.lower().endswith(".tex") or _is_input(n, body) or _is_read(n, code)
    }
    # Only the pictures the class's files or the preamble name (Elsevier's icons), not
    # the sample's figures.
    used = preamble + "\n".join(files.values())
    pictures = {n: d for n, d in pictures.items() if Path(n).stem in used}
    # An .eps beside a PDF or PNG of the same name is left out: Tectonic picks the .eps
    # first and can't include it (Frontiers' logos).
    others = {str(Path(n).with_suffix("")) for n in pictures if not n.lower().endswith(".eps")}
    dropped = [
        n for n in pictures if n.lower().endswith(".eps") and str(Path(n).with_suffix("")) in others
    ]
    pictures = {n: d for n, d in pictures.items() if n not in dropped}
    # The class's own \includegraphics{./logo1.eps} then takes the PDF.
    for name in dropped:
        eps = re.compile(r"(\{[^{}]*?)" + re.escape(Path(name).name) + r"\}")
        repl = r"\g<1>" + Path(name).stem + "}"
        files = {
            n: eps.sub(repl, t) if n.lower().endswith((".cls", ".sty")) else t
            for n, t in files.items()
        }
    files, missing = without_missing_pictures(files, set(pictures))
    for name in missing:
        found.notes.append(tx("template_import.the_class_s_picture_isn", name=name))
    code = "\n".join(t for n, t in files.items() if n.lower().endswith((".cls", ".sty")))
    # The class sets its style itself (MDPI's, one per journal): the plainest named.
    styles = re.findall(r"^[^%\n]*\\bibliographystyle\s*\{([^}]+)\}", code, re.M)
    own_style = min((x.strip() for x in styles), key=len, default="")
    if not bst and own_style:
        bst = own_style
    found.latex = {
        "class": cls,
        "options": kept,
        "all_options": options,
        "preamble": clean_preamble(preamble),
        "setup": setup_commands(document),
        # The sample gives its title a short form: some classes need one (OUP's).
        "class_bst": bool(own_style) and bst == own_style,
        "sample_title": _sample_title(preamble + document),
        "title_short": bool(re.search(r"\\title\s*\[", document)),
        # The abstract as a command, \\abstract{…} (OUP's), not an environment.
        "abstract_command": "\\begin{abstract}" not in document
        and bool(re.search(r"\\abstract\s*\{", document)),
        "files": files,
        "binary": {n: base64.b64encode(d).decode("ascii") for n, d in pictures.items()},
        "keywords": _keywords_form(document),
        "compiler": "tectonic",
    }
    if not bst and cls == "elsarticle" and "authoryear" in options:
        bst = "elsarticle-harv"  # its author-year citations need its author-year style
    if bst:
        found.latex["bst"] = bst
        found.csl_style = KNOWN_BST.get(bst, _nearest_style(bst))
    found.venue = _venue(preamble)
    stretch = re.search(r"\\(?:linespread|setstretch)\{([\d.]+)\}", preamble)
    if stretch:
        found.values["line_stretch"] = float(stretch.group(1))
    cls_file = f"{cls}.cls"
    if cls_file not in files and cls not in STANDARD_CLASSES:
        found.notes.append(tx("template_import.isn_t_in_the_file", cls_file=cls_file))
    comments = "\n".join(re.findall(r"(?m)^\s*%+\s?(.*)$", source))
    found.text = words("\n\n".join(t for t in (readme, comments, _plain(document)) if t))
    return found


STANDARD_CLASSES = (
    "article",
    "report",
    "book",
    "letter",
    "IEEEtran",
    "llncs",
    "elsarticle",
    "acmart",
)


_PICTURE = re.compile(r"\\includegraphics\s*(?:\[[^\]]*\])?\s*\{([^{}]+)\}")


def without_missing_pictures(
    files: dict[str, str], pictures: set[str]
) -> tuple[dict[str, str], list[str]]:
    """The class's files with each picture they name that isn't among `pictures` left
    out, so a paper still compiles (Frontiers' class uploaded alone, without its logo);
    and those pictures' names. A name made by a macro (\\@journal, #1) is kept."""
    have = {Path(n).stem for n in pictures}
    missing: set[str] = set()

    def leave_out(m: re.Match[str]) -> str:
        name = m.group(1).strip()
        if "\\" in name or "#" in name or Path(name).stem in have:
            return m.group(0)
        missing.add(Path(name).name)
        # An empty box where the picture was: it starts a paragraph as the picture did
        # (Frontiers' \\flushleft before its logo is closed only by one).
        return "\\mbox{}"

    out = {
        n: _PICTURE.sub(leave_out, t) if n.lower().endswith((".cls", ".sty")) else t
        for n, t in files.items()
    }
    return out, sorted(missing)


def _from_zip(path: Path) -> tuple[dict[str, str], dict[str, bytes], str]:
    files: dict[str, str] = {}
    pictures: dict[str, bytes] = {}
    readme: list[str] = []
    kept = picture_bytes = 0
    try:
        with zipfile.ZipFile(path) as zf:
            infos = [i for i in zf.infolist() if not i.is_dir() and _safe(i.filename)]
            # Paths from the folder the main .tex is in (publishers zip a folder).
            names = [i.filename for i in infos]
            root = _common_folder(names)
            samples = {n[len(root) : -4].lower() for n in names if n.lower().endswith(".tex")}
            # The small files first, so a class's icons fit before a sample's figures.
            for info in sorted(infos, key=lambda i: i.file_size):
                name = info.filename[len(root) :]
                lower = name.lower()
                if info.file_size > MOST_KEPT or lower.startswith(("doc/", "docs/")):
                    continue  # the class's manual isn't needed to compile
                if lower.endswith(TEXT_FILES):
                    kept += info.file_size
                    if kept > MOST_KEPT:
                        raise FileProblem(tx("template_import.the_class_s_files_are"))
                    files[name] = _text(zf.read(info))
                elif lower.endswith(PICTURE_FILES):
                    # In folders too: the class's own (Elsevier's thumbnails/cas-email.jpeg).
                    stem = lower[:-4].rsplit("/", 1)[-1]
                    if lower.endswith(".pdf") and (
                        lower[:-4] in samples or "sample" in stem or "template" in stem
                    ):
                        continue  # the sample paper compiled, not a picture the class uses
                    if picture_bytes + info.file_size <= MOST_PICTURES:
                        picture_bytes += info.file_size
                        pictures[name] = zf.read(info)
                elif lower.endswith((".txt", ".md")) or "readme" in lower:
                    readme.append(_text(zf.read(info))[:4000])
    except zipfile.BadZipFile as exc:
        raise FileProblem(tx("template_import.the_zip_file_is_damaged")) from exc
    return files, pictures, "\n\n".join(readme)


def _safe(name: str) -> bool:
    parts = PurePosixPath(name).parts
    return (
        bool(parts) and not name.startswith("/") and ".." not in parts and "__MACOSX" not in parts
    )


def _common_folder(names: list[str]) -> str:
    """The folder every file is in ("" when none): the paths are kept from there."""
    folders = {n.split("/", 1)[0] for n in names}
    if len(folders) == 1 and all("/" in n for n in names):
        return next(iter(folders)) + "/"
    return ""


def _text(data: bytes) -> str:
    for encoding in ("utf-8", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def _main_tex(files: dict[str, str]) -> str | None:
    """The sample document: a .tex with \\documentclass and \\begin{document}; the one
    named like a template first."""
    candidates = [
        n
        for n, t in files.items()
        if n.lower().endswith(".tex") and "\\documentclass" in t and "\\begin{document}" in t
    ]
    if not candidates:
        return None

    classes = {PurePosixPath(n).with_suffix("").as_posix() for n in files if n.endswith(".cls")}

    def rank(name: str) -> tuple[int, int, int, str]:
        lower = name.lower()
        stem = PurePosixPath(lower).stem
        # A class's manual (llncsdoc.tex) or supplementary material isn't the sample.
        aside = any(w in stem for w in ("doc", "supp", "manual", "guide"))
        liked = any(w in lower for w in ("template", "sample", "main", "conference", "article"))
        m = re.search(r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}", files[name])
        own = bool(m) and m.group(1).strip() in classes
        return (1 if aside else 0, 0 if own else 1, 0 if liked else 1, f"{name.count('/')}{lower}")

    best = sorted(candidates, key=rank)[0]
    return None if rank(best)[0] and classes else best


def _is_input(name: str, body: str) -> bool:
    """Whether a .tex file is one the preamble reads in (\\input{macros})."""
    stem = PurePosixPath(name).with_suffix("").as_posix()
    return bool(re.search(r"\\(?:input|include)\{" + re.escape(stem) + r"(?:\.tex)?\}", body))


def _is_read(name: str, code: str) -> bool:
    """Whether a class's file reads the .tex in (\\input{Definitions/journalnames})."""
    stem = re.escape(PurePosixPath(name).stem)
    return bool(re.search(r"\\(?:input|include|InputIfFileExists)\s*\{[^}]*" + stem, code))


def _no_comments(text: str) -> str:
    """TeX without its comments (a % not escaped, to the end of the line)."""
    return re.sub(r"(?<!\\)%.*", "", text)


def _command_arg(text: str, command: str) -> str:
    m = re.search(r"\\" + command + r"\s*\{([^}]*)\}", text)
    return m.group(1).strip() if m else ""


def _base_for(cls: str, options: list[str]) -> str:
    """The built-in on the same class, by the class's format option."""
    if cls == "IEEEtran":
        return "ieee-journal" if "journal" in options else "ieee-conference"
    if cls == "acmart":
        from sciribe.core.latex.templates import TEMPLATES

        for t in TEMPLATES.values():
            if t.class_name == "acmart" and set(t.class_options) & set(options):
                return t.key
        return "acm-conference" if "acm-conference" in TEMPLATES else ""
    known = {"llncs": "springer-lncs", "elsarticle": "elsevier", "cas-dc": "elsevier"}
    return known.get(cls, known["cas-dc"] if cls == "cas-sc" else "")


def clean_preamble(preamble: str) -> str:
    """The template's preamble without what belongs to a paper (its title, authors) and
    the packages Sciribe loads itself with its own options."""
    out = preamble
    for command in CONTENT_COMMANDS:
        out = _drop_command(out, command)
    lines = []
    for line in out.splitlines():
        m = re.match(r"(\s*\\usepackage\s*(?:\[[^\]]*\])?\s*)\{([^}]*)\}(.*)", line)
        if m:
            names = [n.strip() for n in m.group(2).split(",")]
            kept = [n for n in names if n and n not in SCIRIBE_OWN]
            if len(kept) < len(names):
                # Sciribe's own left out, the others kept (Frontiers: url,hyperref,lineno).
                if not kept:
                    continue
                line = f"{m.group(1)}{{{','.join(kept)}}}{m.group(3)}"
        lines.append(line.rstrip())
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n" if text.strip() else ""


def _drop_command(text: str, command: str) -> str:
    """Every \\command[opt]{arg}{arg}… removed, braces matched."""
    pattern = re.compile(r"\\" + re.escape(command) + r"(?![A-Za-z@])\*?")
    out, at = [], 0
    while m := pattern.search(text, at):
        out.append(text[at : m.start()])
        at = _arguments_end(text, m.end())
    out.append(text[at:])
    return "".join(out)


def _arguments_end(text: str, i: int) -> int:
    """Where a command's [opt]{arg}… after `i` end, braces matched."""
    while True:
        j = i
        while j < len(text) and text[j] in " \t":
            j += 1
        if j < len(text) and text[j] in "[{":
            close = "]" if text[j] == "[" else "}"
            depth, k = 0, j
            while k < len(text):
                if text[k] == text[j]:
                    depth += 1
                elif text[k] == close:
                    depth -= 1
                    if depth == 0:
                        break
                k += 1
            i = k + 1
        else:
            return i


# Commands in the sample's opening that aren't a paper's own text, set up commands
# the class needs (OUP's \\journaltitle, \\vol): kept with the preamble.
_NOT_SETUP = {
    *CONTENT_COMMANDS, "begin", "end", "section", "abstract", "ead", "cortext", "fnref",
    "tnotetext", "affil", "ORCID", "label", "input", "include", "vspace", "noindent",
}  # fmt: skip


def _sample_title(text: str) -> str:
    """The sample's own title (\\title or \\Title), to tell if a PDF prints it."""
    m = re.search(r"\\[Tt]itle\s*(?:\[[^\]]*\])?\s*\{([^{}]{4,200})\}", text)
    return " ".join(m.group(1).split()) if m else ""


def setup_commands(document: str) -> str:
    """The sample's set-up commands between \\begin{document} and its title's end."""
    ends = [
        m.start()
        for m in re.finditer(r"\\(?:maketitle|section|begin\{abstract\}|abstract\b)", document)
    ]
    head = document[: min(ends)] if ends else ""
    head = head.replace("\\begin{document}", "", 1)
    out, at = [], 0
    line = re.compile(r"^[ \t]*\\([A-Za-z]+)\*?", re.M)
    while m := line.search(head, at):
        stop = _arguments_end(head, m.end())
        bare = m.group(1) in ("onecolumn", "twocolumn")  # Frontiers' \onecolumn
        if m.group(1) not in _NOT_SETUP and (stop > m.end() or bare):
            out.append(head[m.start() : stop].strip())
        at = max(stop, m.end())
    return "\n".join(out)


def _keywords_form(document: str) -> list[str]:
    """How the sample writes its keywords: ["env", name] or ["command", name]."""
    for env in ("IEEEkeywords", "keyword", "keywords"):
        if f"\\begin{{{env}}}" in document:
            return ["env", env]
    if re.search(r"\\keywords\s*\{", document):
        return ["command", "keywords"]
    return []


def _venue(preamble: str) -> str:
    for pattern in (
        r"\\journal(?:name|title)?\{([^}]+)\}",
        r"\\acmConference(?:\[[^\]]*\])?\{([^}]+)\}",
        r"\\acmJournal\{([^}]+)\}",
        r"\\conference\{([^}]+)\}",
        r"\\jname\{([^}]+)\}",
    ):
        m = re.search(pattern, preamble)
        if m and m.group(1).strip():
            return " ".join(m.group(1).split())
    return ""


def _nearest_style(bst: str) -> str:
    """The Word view's style for a .bst Sciribe doesn't know: author-date for natbib's
    names, else numbered."""
    lower = bst.lower()
    if any(w in lower for w in ("nat", "harv", "apa", "author", "chicago", "agu", "ametsoc")):
        return "apa"
    return "ieee"


def _plain(document: str) -> str:
    """A sample's text without most commands, for the AI to read its instructions."""
    text = re.sub(
        r"\\begin\{(figure|table|equation|align)\*?\}.*?\\end\{\1\*?\}", " ", document, flags=re.S
    )
    text = re.sub(r"\\[A-Za-z@]+\*?(\[[^\]]*\])?", " ", text)
    return re.sub(r"[{}]", "", text)
