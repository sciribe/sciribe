"""A LaTeX paper imported (PLAN.md §7, Phase 11 step 11a): a .tex, a .zip or a .tar.gz
(arXiv's sources, Overleaf's download), its \\input files followed, its figures, its
.bib or its reference list, its %[Sciribe comment] lines read back as comments.

The paper is brought into the form Sciribe writes: the title, the authors, the abstract
and the keywords as its opening fields wherever the paper set them (the preamble, an
Elsevier frontmatter); each figure with one picture and a caption as a figure block;
everything else read by the LaTeX view's own parser, which keeps what it can't show as
LaTeX blocks, so nothing is lost. The template is read from the class and the preamble
as *From an existing paper* reads it (steps 7h, 7l).
"""

from __future__ import annotations

import io
import json
import re
import tarfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from sciribe.core.citations.references import from_bibtex
from sciribe.core.document.images import ImageRefused, figure_key, new_asset
from sciribe.core.document.model import (
    Affiliation,
    Author,
    Block,
    Comment,
    Document,
    Reply,
    Span,
    new_id,
)
from sciribe.core.latex.authors import read_authors
from sciribe.core.latex.comments import comment_text
from sciribe.core.latex.parser import (
    HEADING_COMMANDS,
    Unsupported,
    _parse_inline,
    parse_chunk,
    split_chunks,
)
from sciribe.core.latex.templates import (
    TEMPLATES,
    Template,
    built_fields,
    get_template,
    paper_template,
)
from sciribe.core.template_import.extracted import Extracted, closest_builtin
from sciribe.core.template_import.latex import read_latex_files
from sciribe.core.text import tx

from .import_base import (
    Check,
    Imported,
    ImportProblem,
    PlainReference,
    apply_marker,
    sciribe_marker,
)

TEXT_FILES = (
    ".tex", ".bib", ".bbl", ".cls", ".sty", ".bst", ".clo", ".cfg", ".def", ".fd", ".bbx",
    ".cbx", ".dbx", ".lbx", ".ldf", ".txt",
)  # fmt: skip
PICTURE_FILES = (".png", ".jpg", ".jpeg", ".pdf", ".eps", ".gif")
MOST_FILE = 40 * 1024 * 1024
MOST_PROJECT = 300 * 1024 * 1024
MOST_FILES = 3000
# Sciribe's own LaTeX export says what it was made with (Phase 10 step 10b).
SCIRIBE_MARK = re.compile(r"^%% Sciribe: (\{.*\})\s*$", re.M)
SCIRIBE_PREAMBLE = "set by Sciribe"


# ------------------------------------------------------------------ the project
@dataclass
class Project:
    name: str  # the file imported
    files: dict[str, str] = field(default_factory=dict)  # text files by path
    binary: dict[str, bytes] = field(default_factory=dict)  # pictures by path
    main: str = ""


def _text(data: bytes) -> str:
    for encoding in ("utf-8", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def _safe(name: str) -> bool:
    parts = PurePosixPath(name).parts
    return (
        bool(parts)
        and not name.startswith("/")
        and ".." not in parts
        and "__MACOSX" not in parts
        and not any(p.startswith("._") for p in parts)
    )


def _keep(project: Project, name: str, data: bytes) -> None:
    lower = name.lower()
    if lower.endswith(TEXT_FILES):
        project.files[name] = _text(data)
    elif lower.endswith(PICTURE_FILES):
        project.binary[name] = data


def _strip_root(project: Project) -> None:
    """Paths from the folder every file is in (a zip of a folder)."""
    names = [*project.files, *project.binary]
    tops = {n.split("/", 1)[0] for n in names}
    if len(tops) == 1 and names and all("/" in n for n in names):
        cut = len(next(iter(tops))) + 1
        project.files = {k[cut:]: v for k, v in project.files.items()}
        project.binary = {k[cut:]: v for k, v in project.binary.items()}


def load_project(path: Path) -> Project:
    """The paper's files; ImportProblem when they can't be read."""
    project = Project(path.name)
    lower = path.name.lower()
    total = 0
    try:
        with path.open("rb") as f:
            head = f.read(262)
        if head.startswith(b"PK"):
            lower = "x.zip"
        elif head.startswith(b"\x1f\x8b") or head[257:262] == b"ustar":
            lower = "x.tar.gz"
    except OSError as exc:
        raise ImportProblem(tx("import.the_file_could_not_be", exc=exc.strerror or exc)) from exc
    try:
        if lower.endswith(".zip"):
            with zipfile.ZipFile(path) as zf:
                for info in zf.infolist():
                    if info.is_dir() or not _safe(info.filename) or info.file_size > MOST_FILE:
                        continue
                    total += info.file_size
                    if total > MOST_PROJECT or len(project.files) > MOST_FILES:
                        raise ImportProblem(tx("import.the_project_is_larger_than"))
                    _keep(project, info.filename, zf.read(info))
        elif lower.endswith((".tar.gz", ".tgz", ".tar", ".gz")):
            project = _from_tar(path, project)
        else:
            # A .tex alone: its folder holds the rest (its \input files, figures, .bib),
            # read as the paper names them.
            project.files[path.name] = _text(path.read_bytes())
            project.main = path.name
            _from_folder(path.parent, project)
    except (zipfile.BadZipFile, tarfile.TarError, EOFError) as exc:
        raise ImportProblem(tx("import.the_archive_is_damaged")) from exc
    except OSError as exc:
        raise ImportProblem(tx("import.the_file_could_not_be", exc=exc.strerror or exc)) from exc
    if not project.main:
        _strip_root(project)
        project.main = main_tex(project.files) or ""
    if not project.main:
        raise ImportProblem(tx("import.no_latex_document"))
    return project


def _from_tar(path: Path, project: Project) -> Project:
    total = 0
    try:
        tar = tarfile.open(path, "r:*")
    except tarfile.ReadError:
        # arXiv's source of a single file: gzipped .tex, not a tar.
        import gzip

        data = gzip.decompress(path.read_bytes())
        project.files["main.tex"] = _text(data)
        return project
    with tar:
        for member in tar.getmembers():
            if not member.isfile() or not _safe(member.name) or member.size > MOST_FILE:
                continue
            total += member.size
            if total > MOST_PROJECT or len(project.files) > MOST_FILES:
                raise ImportProblem(tx("import.the_project_is_larger_than"))
            f = tar.extractfile(member)
            if f is not None:
                _keep(project, member.name, f.read())
    return project


def _from_folder(folder: Path, project: Project) -> None:
    """The files a .tex's folder holds (two levels down), the usual project layout."""
    count = total = 0
    for depth in ("*", "*/*", "*/*/*"):
        for p in folder.glob(depth):
            if not p.is_file() or p.name.startswith("."):
                continue
            rel = p.relative_to(folder).as_posix()
            if rel in project.files or not rel.lower().endswith((*TEXT_FILES, *PICTURE_FILES)):
                continue
            size = p.stat().st_size
            count += 1
            total += size
            if size > MOST_FILE or count > MOST_FILES or total > MOST_PROJECT:
                continue
            _keep(project, rel, p.read_bytes())


def main_tex(files: dict[str, str]) -> str | None:
    """The paper's document: a .tex with \\documentclass and \\begin{document}; the one
    named main, ms, paper or like the project first, the shortest path."""
    found = [
        n
        for n, t in files.items()
        if n.lower().endswith(".tex")
        and re.search(r"^[^%\n]*\\documentclass", t, re.M)
        and "\\begin{document}" in t
    ]
    if not found:
        return None

    def rank(name: str) -> tuple[int, int, str]:
        stem = PurePosixPath(name).stem.lower()
        liked = any(w in stem for w in ("main", "ms", "paper", "article", "arxiv", "manuscript"))
        aside = any(w in stem for w in ("supp", "appendix", "response", "rebuttal", "cover"))
        return (1 if aside else 0, 0 if liked else 1, f"{name.count('/')}{len(name):04d}{name}")

    return sorted(found, key=rank)[0]


# ------------------------------------------------------------------ reading helpers
def no_comments(text: str) -> str:
    """TeX without its comments, the %[Sciribe comment] blocks kept (their head and
    its indented lines). A line that was only a comment goes entirely, as in TeX: it
    doesn't end a paragraph."""
    out: list[str] = []
    in_sciribe = False
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped.startswith("%[Sciribe comment"):
            in_sciribe = True
            out.append(line)
            continue
        if in_sciribe and re.match(r"^%\s{2,}\S", stripped):
            out.append(line)
            continue
        in_sciribe = False
        if stripped.startswith("%"):
            continue  # a whole line of comment
        out.append(re.sub(r"(?<!\\)%.*", "", line))
    return "\n".join(out)


def _group(text: str, i: int) -> int:
    """The index after the group (braces or brackets) opening at text[i]."""
    pairs = {"{": "}", "[": "]"}
    close = pairs[text[i]]
    opening = text[i]
    depth = 0
    j = i
    while j < len(text):
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == opening:
            depth += 1
        elif ch == close:
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    return len(text)


@dataclass
class Command:
    start: int
    end: int
    options: list[str]
    args: list[str]

    def arg(self, n: int = 0) -> str:
        return self.args[n] if n < len(self.args) else ""


def find_commands(text: str, name: str, args: int = 1) -> list[Command]:
    """Each \\name[opt]{arg}… in the text, its arguments read with their braces."""
    out: list[Command] = []
    for m in re.finditer(r"\\" + name + r"(?![A-Za-z@])\*?", text):
        j = m.end()
        options: list[str] = []
        values: list[str] = []
        while True:
            k = j
            while k < len(text) and text[k] in " \t\n":
                k += 1
            if k < len(text) and text[k] == "[" and not values:
                end = _group(text, k)
                options.append(text[k + 1 : end - 1])
                j = end
                continue
            if k < len(text) and text[k] == "{" and len(values) < args:
                end = _group(text, k)
                values.append(text[k + 1 : end - 1])
                j = end
                continue
            break
        if len(values) == args:
            out.append(Command(m.start(), j, options, values))
    return out


def environments(text: str, name: str) -> list[tuple[int, int, str]]:
    """Each \\begin{name}…\\end{name}: its start, end and inside."""
    out = []
    pattern = re.compile(r"\\begin\{" + re.escape(name) + r"\}")
    for m in pattern.finditer(text):
        end = text.find("\\end{" + name + "}", m.end())
        if end < 0:
            continue
        out.append((m.start(), end + len(name) + 6, text[m.end() : end]))
    return out


def _cut(text: str, spans: list[tuple[int, int]]) -> str:
    for start, end in sorted(spans, reverse=True):
        text = text[:start] + text[end:]
    return text


_INPUT = re.compile(r"\\(input|include|subfile)\s*\{([^{}]+)\}|\\input\s+([^\s{}\\%]+)")


def flatten(text: str, project: Project, here: str = "", depth: int = 0) -> str:
    """\\input, \\include and \\subfile replaced by their files (a subfile's document
    only), as LaTeX reads them; a file not in the project stays as written."""
    if depth > 8:
        return text
    text = no_comments(text)

    def inline(m: re.Match[str]) -> str:
        command = m.group(1) or "input"
        name = (m.group(2) or m.group(3) or "").strip()
        found = _find(project.files, name, here, (".tex", ""))
        if found is None:
            return m.group(0)
        inner = project.files[found]
        if command == "subfile" and "\\begin{document}" in inner:
            inner = inner.split("\\begin{document}", 1)[1].split("\\end{document}", 1)[0]
        folder = str(PurePosixPath(found).parent)
        body = flatten(inner, project, "" if folder == "." else folder, depth + 1)
        return ("\n\\clearpage\n" if command == "include" else "") + body + "\n"

    return _INPUT.sub(inline, text)


def _find(files: dict, name: str, here: str, suffixes: tuple[str, ...]) -> str | None:
    name = name.strip().strip('"').replace("\\", "/")
    if name.startswith("./"):
        name = name[2:]
    folders = ["", here] if here else [""]
    for folder in folders:
        for suffix in suffixes:
            candidate = str(PurePosixPath(folder) / (name + suffix)) if folder else name + suffix
            if candidate in files:
                return candidate
    lowered = {k.lower(): k for k in files}
    for suffix in suffixes:
        if (name + suffix).lower() in lowered:
            return lowered[(name + suffix).lower()]
    return None


# ------------------------------------------------------------------ Sciribe's comments
_COMMENT_HEAD = re.compile(
    r"^%\[Sciribe comment(?: · ([^·\]]*))?(?: · ([^\]]*))?\](?: on \"(.*)\")?:?\s*(.*)$"
)
_REPLY = re.compile(r"^%\s+↳\s*([^·:]*?)(?:\s*·\s*([^:]*))?:\s*(.*)$")


def read_comment_lines(lines: list[str], time: str) -> tuple[Comment, str] | None:
    """A %[Sciribe comment …] block (Phase 10's form, or one typed by a co-author in
    Overleaf) as a comment and the words it is on ("" for the paragraph)."""
    head = _COMMENT_HEAD.match(lines[0].strip())
    if not head:
        return None
    author = (head.group(1) or "").strip() or "Co-author"
    words = head.group(3) or ""
    text: list[str] = [head.group(4).strip()] if head.group(4).strip() else []
    comment = Comment(new_id("c"), author, time, "")
    for line in lines[1:]:
        stripped = line.strip()
        if stripped.strip("% ") == "[resolved]":
            comment.resolved = True
            continue
        reply = _REPLY.match(stripped)
        if reply:
            comment.replies.append(
                Reply(reply.group(1).strip() or "Co-author", time, reply.group(3))
            )
            continue
        text.append(stripped.lstrip("%").strip())
    comment.text = "\n".join(t for t in text if t)
    return comment, words


def _take_comments(chunk: str) -> tuple[str, list[list[str]]]:
    """The chunk without its %[Sciribe comment] blocks, and those blocks' lines."""
    blocks: list[list[str]] = []
    kept: list[str] = []
    current: list[str] | None = None
    for line in chunk.split("\n"):
        stripped = line.strip()
        if stripped.startswith("%[Sciribe comment"):
            current = [stripped]
            blocks.append(current)
            continue
        if current is not None and re.match(r"^%\s{2,}\S", stripped):
            current.append(stripped)
            continue
        current = None
        kept.append(line)
    return "\n".join(kept), blocks


# ------------------------------------------------------------------ the opening fields
AUTHOR_COMMANDS = (
    "author", "affiliation", "affil", "institute", "address", "email", "orcid", "orcidID",
    "IEEEauthorblockN", "IEEEauthorblockA", "corresp", "cortext", "ead", "fnref", "fntext",
    "thanks", "authornote", "institution", "city", "country", "state", "postcode",
    "streetaddress", "authorsaddresses", "equalcont", "Author", "Address", "authorrunning",
    "titlerunning", "AuthorNames", "AuthorCitation", "correspondence",
)  # fmt: skip


@dataclass
class Front:
    title: str = ""
    authors: str = ""
    abstract: str = ""
    keywords: list[str] = field(default_factory=list)


def take_front(text: str) -> tuple[Front, str]:
    """The title, the authors (as written), the abstract and the keywords, wherever the
    paper sets them; the text without them (and without \\maketitle)."""
    front = Front()
    cuts: list[tuple[int, int]] = []
    titles = find_commands(text, "title")
    if titles:
        # The last one set wins in LaTeX; an empty \title{} placeholder doesn't count.
        front.title = next((c.arg() for c in reversed(titles) if c.arg().strip()), "")
        cuts += [(c.start, c.end) for c in titles]
    pieces: list[tuple[int, str]] = []
    # Only before the first section: an \email in the acknowledgements isn't an author's.
    begin = text.find("\\begin{document}")
    first = re.compile(r"\\section\*?\s*\{").search(text, max(begin, 0))
    limit = first.start() if first else len(text)
    for name in AUTHOR_COMMANDS:
        if name in ("thanks",):
            continue  # inside \title or \author
        for c in find_commands(text, name):
            if c.start >= limit or any(a <= c.start < b for a, b in cuts):
                continue
            pieces.append((c.start, text[c.start : c.end]))
            cuts.append((c.start, c.end))
    front.authors = "\n".join(p for _, p in sorted(pieces))
    abstract = environments(text, "abstract")
    if abstract:
        start, end, inside = abstract[0]
        front.abstract = inside.strip()
        cuts.append((start, end))
    else:
        command = find_commands(text, "abstract")
        if command:
            front.abstract = command[0].arg().strip()
            cuts.append((command[0].start, command[0].end))
    for env in ("IEEEkeywords", "keywords", "keyword"):
        found = environments(text, env)
        if found:
            start, end, inside = found[0]
            front.keywords = _keyword_list(inside)
            cuts.append((start, end))
            break
    else:
        for name in ("keywords", "keyword", "Keywords"):
            command = find_commands(text, name)
            if command:
                front.keywords = _keyword_list(command[0].arg())
                cuts.append((command[0].start, command[0].end))
                break
    for c in find_commands(text, "maketitle", 0):
        cuts.append((c.start, c.end))
    rest = _cut(text, cuts)
    rest = re.sub(r"\\(?:begin|end)\{frontmatter\}", "", rest)
    return front, rest


def _keyword_list(text: str) -> list[str]:
    text = re.sub(r"\\(?:sep|and|kwd)\b|;|·|\\\\", ",", text)
    text = re.sub(r"\\[A-Za-z]+\*?\s*(?:\{[^{}]*\})?", " ", text)
    return [" ".join(k.split()) for k in text.split(",") if k.strip()]


# ------------------------------------------------------------------ figures
_GRAPHICS = re.compile(r"\\includegraphics\s*(\[[^\]]*\])?\s*\{([^{}]+)\}")


def _graphic_paths(preamble: str) -> list[str]:
    found = find_commands(preamble, "graphicspath")
    if not found:
        return [""]
    return [""] + re.findall(r"\{([^{}]*)\}", found[0].arg())


class Figures:
    """The pictures the paper includes, made assets of the paper as they are found."""

    def __init__(self, project: Project, preamble: str, document: Document) -> None:
        self.project = project
        self.paths = _graphic_paths(preamble)
        self.document = document
        self.by_name: dict[str, str] = {}  # the name as written → assets/<id>/<name>
        self.missing: list[str] = []
        self.refused: list[str] = []

    def asset_path(self, name: str) -> str | None:
        if name in self.by_name:
            return self.by_name[name]
        if name in self.by_name.values():
            return name  # already the paper's own copy
        for folder in self.paths:
            candidate = (folder.rstrip("/") + "/" + name) if folder else name
            found = _find(
                self.project.binary, candidate, "", ("", ".pdf", ".png", ".jpg", ".jpeg", ".eps")
            )
            if found is not None:
                break
        else:
            self.missing.append(name)
            return None
        data = self.project.binary[found]
        if found.lower().endswith(".eps"):
            self.refused.append(PurePosixPath(found).name)
            return None
        try:
            asset = new_asset(data, PurePosixPath(found).name)
        except ImageRefused:
            self.refused.append(PurePosixPath(found).name)
            return None
        self.document.assets[asset.id] = asset
        path = f"assets/{asset.id}/{asset.name}"
        self.by_name[name] = path
        return path

    def rewrite(self, text: str) -> str:
        """Every \\includegraphics pointed at the paper's own copy."""

        def one(m: re.Match[str]) -> str:
            path = self.asset_path(m.group(2).strip())
            if path is None:
                return m.group(0)
            return f"\\includegraphics{m.group(1) or ''}{{{path}}}"

        return _GRAPHICS.sub(one, text)


_WIDTH = re.compile(r"width\s*=\s*([\d.]*)\s*\\(?:linewidth|columnwidth|textwidth|hsize)")


def figure_block(chunk: str, figures: Figures, taken: set[str]) -> Block | None:
    """A figure of one picture and a caption as Sciribe's figure block; None for any
    other (several pictures, subfigures: kept as LaTeX)."""
    m = re.fullmatch(
        r"\s*\\begin\{((?:wrap)?figure\*?)\}(\[[^\]]*\])?(?:\{[^{}]*\}){0,2}(.*)\\end\{\1\}\s*",
        chunk,
        re.S,
    )
    if not m:
        return None
    env, placement, inside = m.group(1), m.group(2) or "", m.group(3)
    pictures = list(_GRAPHICS.finditer(inside))
    if len(pictures) != 1 or re.search(r"\\begin\{(?:subfigure|minipage|tabular)", inside):
        return None
    captions = find_commands(inside, "caption")
    if len(captions) != 1:
        return None
    path = figures.asset_path(pictures[0].group(2).strip())
    if path is None:
        return None
    caption = captions[0].arg()
    labels = find_commands(inside, "label")
    key = labels[0].arg().strip() if labels else ""
    caption_text = re.sub(r"\\label\{[^{}]*\}", "", caption).strip()
    try:
        spans = _parse_inline(caption_text)
    except Unsupported:
        return None
    share = 1.0
    width = _WIDTH.search(pictures[0].group(1) or "")
    if width:
        share = float(width.group(1) or 1)
    nearest = min((100, 75, 50), key=lambda w: abs(w - share * 100))
    if not key:
        key = figure_key("".join(s.text for s in spans), taken)
    taken.add(key)
    return Block(
        "image",
        spans,
        asset=path.removeprefix("assets/"),  # a figure names its asset as <id>/<name>
        width=nearest,
        wide=env == "figure*",
        key=key,
        placement=placement.strip("[]"),
    )


# ------------------------------------------------------------------ references
def bibitems(text: str) -> list[PlainReference]:
    """A thebibliography's entries: each \\bibitem's key and text."""
    out: list[PlainReference] = []
    parts = re.split(r"\\bibitem\s*", text)
    for part in parts[1:]:
        label = ""
        if part.startswith("["):
            end = _group(part, 0)
            label, part = part[1 : end - 1], part[end:]
        part = part.lstrip()
        if not part.startswith("{"):
            continue
        end = _group(part, 0)
        key, entry = part[1 : end - 1].strip(), part[end:]
        entry = re.sub(r"\\end\{thebibliography\}.*", "", entry, flags=re.S)
        entry = re.sub(r"\\newblock\s*", " ", entry)
        out.append(PlainReference(plain_latex(entry), key, plain_latex(label)))
    return out


_MACRO = re.compile(
    r"\\(?:newcommand|renewcommand|providecommand|DeclareRobustCommand)\*?\s*"
    r"\{?\\([A-Za-z@]+)\}?\s*(\[0\])?\s*\{|\\def\s*\\([A-Za-z@]+)\s*\{"
)


_LATEX_PARAMETERS = {
    "arraystretch", "baselinestretch", "tabcolsep", "arraycolsep", "textfraction",
    "topfraction", "bottomfraction", "floatpagefraction", "dbltopfraction",
}  # fmt: skip
_DEFINING = re.compile(
    r"\\(?:(?:re)?newcommand|providecommand|DeclareRobustCommand|def|let|setlength"
    r"|addtolength)\*?\s*\{?\s*$"
)


def expand_macros(preamble: str, body: str) -> str:
    """The preamble's short macros without arguments (\\newcommand\\bert{BERT\\xspace})
    written out in the body, so their paragraphs read as text."""
    macros: dict[str, str] = {}
    for m in _MACRO.finditer(preamble):
        name = m.group(1) or m.group(3)
        if name in _LATEX_PARAMETERS:
            continue
        end = _group(preamble, m.end() - 1)
        inside = preamble[m.end() : end - 1]
        if "#" in inside or len(inside) > 160:
            continue
        if re.search(r"\\(?:begin|end|par|def|newcommand|ifx|if|else|fi|makeatletter)\b", inside):
            continue
        if not re.search(r"[A-Za-z]", inside):
            continue  # a number or a length: a setting, not text
        macros[name] = re.sub(r"\\xspace\b\s*", "", inside).strip()
    if not macros:
        return body
    names = sorted(macros, key=len, reverse=True)
    pattern = re.compile(r"\\(" + "|".join(map(re.escape, names)) + r")(?![A-Za-z@])(\{\})?")

    def written(m: re.Match[str]) -> str:
        before = body_now[max(0, m.start() - 24) : m.start()]
        if _DEFINING.search(before):
            return m.group(0)  # \renewcommand{\name}: the name, not its text
        return macros[m.group(1)]

    for _ in range(3):  # a macro using another
        body_now = body
        new = pattern.sub(written, body)
        if new == body:
            break
        body = new
    # Their definitions in the body itself, now written out, left out.
    for m in reversed(list(_MACRO.finditer(body))):
        if (m.group(1) or m.group(3)) in macros:
            end = _group(body, m.end() - 1)
            body = body[: m.start()] + body[end:]
    return body


def plain_latex(text: str) -> str:
    """LaTeX as plain text, near enough to read a reference."""
    text = re.sub(r"\\(?:emph|textit|textbf|textsc|bf|it|em|url|href\{[^{}]*\})\s*", "", text)
    text = re.sub(r"\\(?:&|%|_|#|\$)", lambda m: m.group(0)[1], text)
    text = re.sub(r"\\[A-Za-z]+\*?", "", text)
    text = text.replace("~", " ").replace("{", "").replace("}", "").replace("--", "–")
    return " ".join(text.split())


_CITE_KEYS = re.compile(
    r"\\(?!bstctlcite)[A-Za-z]*cite[A-Za-z]*\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^{}]*)\}"
)


def cited_keys(text: str) -> list[str]:
    keys: list[str] = []
    for m in _CITE_KEYS.finditer(text):
        for key in m.group(1).split(","):
            key = key.strip()
            if key and key not in keys:
                keys.append(key)
    return keys


# ------------------------------------------------------------------ the import
def read_latex_paper(path: Path, document: Document) -> tuple[Imported, Extracted]:
    """The paper read into `document` (a new one), and the template its class and
    preamble give; ImportProblem when it can't be read."""
    project = load_project(path)
    source = project.files[project.main]
    mark = SCIRIBE_MARK.search(source)
    made_by = json.loads(mark.group(1)) if mark else {}
    here = str(PurePosixPath(project.main).parent)
    full = flatten(source, project, "" if here == "." else here)
    if "\\begin{document}" not in full:
        raise ImportProblem(tx("import.no_begin_document"))
    preamble, body = full.split("\\begin{document}", 1)
    body = body.split("\\end{document}", 1)[0]
    body = expand_macros(preamble + body, body)
    imported = Imported(document, "latex", path.name)
    pdfs = find_commands(body, "includepdf")
    if pdfs and len(body.strip()) < 400:
        raise ImportProblem(tx("import.the_paper_s_text_is", arg=pdfs[0].arg()))
    imported.from_sciribe = bool(made_by) or SCIRIBE_PREAMBLE in preamble

    # The template: the class and what the preamble sets, as From an existing paper.
    class_files = {n: t for n, t in project.files.items() if not n.lower().endswith(".tex")}
    class_files[project.main] = full
    found = read_latex_files(path.name, class_files, project.binary, main=project.main)
    if not found.base:
        found.base = closest_builtin(found)
    template = get_template(found.base)
    document.template = template.key
    if made_by and apply_marker(document, made_by):
        template = paper_template(document)
        found.base = template.key if template.key in TEMPLATES else found.base

    front, rest = take_front(preamble + "\n\\begin{document}\n" + body)
    front.title = expand_macros(preamble, front.title)
    front.abstract = expand_macros(preamble, front.abstract)
    body = rest.split("\\begin{document}", 1)[1] if "\\begin{document}" in rest else rest

    figures = Figures(project, preamble, document)
    blocks: list[Block] = []
    token = HEADING_COMMANDS.set(template.heading_commands)
    try:
        blocks += _front_blocks(front, template, imported)
        blocks += _body_blocks(body, figures, imported, document)
    finally:
        HEADING_COMMANDS.reset(token)
    document.blocks = blocks

    # The references: the .bib's cited entries, else the reference list's entries.
    cited = cited_keys(body)
    bib_names = [
        n.strip()
        for c in find_commands(full, "bibliography") + find_commands(full, "addbibresource")
        for n in c.arg().split(",")
    ]
    items: list[dict] = []
    for name in bib_names:
        found_bib = _find(project.files, name, "", (".bib", ""))
        if found_bib is None:
            continue
        read = from_bibtex(project.files[found_bib])
        items += [i for i in read.items if i.get("id") not in {x.get("id") for x in items}]
    every = bool(re.search(r"\\nocite\{\*\}", full))
    if items:
        document.references = [i for i in items if every or i.get("id") in cited]
        imported.found["references"] = len(document.references)
    else:
        listed = environments(body, "thebibliography")
        if not listed:
            bbl = _find(project.files, PurePosixPath(project.main).stem, "", (".bbl",))
            bbl = bbl or next((n for n in project.files if n.lower().endswith(".bbl")), None)
            if bbl is not None:
                listed = environments(project.files[bbl], "thebibliography")
        if listed:
            imported.plain_references = bibitems(listed[0][2])
            imported.found["references"] = len(imported.plain_references)
    if (bib_names or imported.plain_references or imported.found["reference list"]) and not any(
        b.type == "references" for b in document.blocks
    ):
        document.blocks.append(Block("references", [Span(template.references_heading)]))
    if bib_names and not items:
        imported.notes.append(tx("import.the_paper_s_bib_file"))

    for name in figures.missing:
        imported.dropped.append(tx("import.the_picture_not_in_the", name=name))
    for name in figures.refused:
        imported.notes.append(tx("import.the_picture_can_t_be", name=name))
    imported.found["figures"] = sum(1 for b in document.blocks if b.type == "image")
    return imported, found


def _front_blocks(front: Front, template: Template, imported: Imported) -> list[Block]:
    fields = {f.key: f for f in built_fields(template)}
    blocks: list[Block] = []
    if front.title:
        block = _parsed("\\title{" + front.title + "}")
        if block is None:
            block = Block("title", [Span(" ".join(plain_latex(front.title).split()))])
            imported.checks.append(Check(block.id, tx("import.the_title_had_latex_sciribe")))
        if block.type == "title":
            blocks.append(block)
            imported.found["title"] = 1
    if front.authors:
        block = Block("authors", source=front.authors)
        read = read_authors(
            "\\author{" + front.authors + "}"
            if not front.authors.lstrip().startswith("\\author")
            else front.authors,
            [],
            [],
            template,
        )
        loose = None if read is not None and read[0] else loose_authors(front.authors)
        if read is not None and read[0]:
            block.authors, block.affiliations = read
            block.source = ""
        elif loose is not None:
            # Read by their look (names, then their lines): put in the form, to check.
            block.authors, block.affiliations = loose
            block.source = ""
            imported.checks.append(
                _later(
                    blocks,
                    tx("import.authors_by_their_look"),
                )
            )
        else:
            imported.front_sure = False
            imported.front_lines = [front.authors]
            imported.front_ids = [block.id]
            imported.checks.append(
                _later(
                    blocks,
                    tx("import.the_authors_are_kept_as"),
                )
            )
        blocks.append(block)
        imported.found["authors"] = max(1, len(block.authors))
    if front.abstract:
        label = fields["abstract"].label_text if "abstract" in fields else ""
        block = _parsed("\\begin{abstract}" + front.abstract + "\\end{abstract}")
        if block is None:
            paragraphs = [
                [Span(" ".join(plain_latex(p).split()))]
                for p in re.split(r"\n\s*\n", front.abstract)
                if p.strip()
            ]
            block = Block("abstract", paragraphs=paragraphs or [[]])
            imported.checks.append(Check(block.id, tx("import.the_abstract_had_latex_sciribe")))
        if block.type == "abstract":
            if label and block.paragraphs:
                block.paragraphs[0].insert(0, Span(label, label=True))
            blocks.append(block)
            imported.found["abstract"] = 1
    if front.keywords:
        label = fields["keywords"].label_text if "keywords" in fields else ""
        block = Block("keywords", [Span(label, label=True)] if label else [])
        block.keywords = front.keywords
        blocks.append(block)
        imported.found["keywords"] = len(front.keywords)
    return blocks


def _parsed(chunk: str) -> Block | None:
    """The chunk parsed, with old font commands made modern if it needs; None when
    Sciribe can't show it."""
    for text in (chunk, modern_fonts(chunk)):
        try:
            block = parse_chunk(text)
        except Unsupported:
            continue
        if block.type != "latex":
            return block
    return None


_LOOSE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def loose_authors(source: str) -> tuple[list[Author], list[Affiliation]] | None:
    """Authors from an \\author{…} written in no form Sciribe knows: each part between
    \\and is a name on its first line, then its affiliation's lines and an e-mail;
    None when a name doesn't look like one (2–6 words, letters)."""
    text = source.strip()
    m = re.match(r"\\author\s*(?:\[[^\]]*\])?\s*\{", text)
    if m:
        text = text[m.end() : _group(text, m.end() - 1) - 1]
    text = re.sub(r"\\(?:thanks|footnote)\s*\{[^{}]*\}", "", text)
    text = re.sub(
        r"\\(?:texttt|textit|textsf|textrm|emph|small|normalsize|footnotesize)\b", "", text
    )
    text = re.sub(r"\$[^$]*\$|\\IEEEauthorrefmark\{[^{}]*\}", "", text)
    authors: list[Author] = []
    places: list[Affiliation] = []
    for part in re.split(r"\\and\b|\\And\b|\\AND\b", text):
        lines = [
            re.sub(r"[{}]|\\[A-Za-z]+\*?", " ", ln).strip(" ,;")
            for ln in re.split(r"\\\\(?:\[[^\]]*\])?|\n", part)
        ]
        lines = [re.sub(r"\s+", " ", ln) for ln in lines if ln.strip(" ,;")]
        if not lines:
            continue
        name, rest = lines[0], lines[1:]
        if not re.fullmatch(r"[A-ZÀ-Þ][\w.'’\- ]+", name) or not 2 <= len(name.split()) <= 6:
            return None
        email = next((e.group() for ln in rest for e in [_LOOSE_EMAIL.search(ln)] if e), "")
        where = [ln for ln in rest if not _LOOSE_EMAIL.search(ln)]
        author = Author(name=name)
        author.email = email or None
        if where:
            place = Affiliation(new_id("a"), "", ", ".join(where))
            known = next((p for p in places if p.organisation == place.organisation), None)
            if known is None:
                places.append(place)
                known = place
            author.affiliations = [known.id]
        authors.append(author)
    return (authors, places) if authors else None


def _later(blocks: list[Block], text: str):
    """A check on the title (the authors block has no text of its own)."""
    title = next((b for b in blocks if b.type == "title"), None)
    return Check(title.id if title else "", text)


def _body_blocks(
    body: str, figures: Figures, imported: Imported, document: Document
) -> list[Block]:
    blocks: list[Block] = []
    taken: set[str] = set()
    pending_comments: list[tuple[Comment, str]] = []
    references_at = -1
    time = "2026-01-01T00:00:00Z"
    from .import_base import now

    time = now()
    # The list of references a chunk of its own: the paragraph before it stays text.
    body = re.sub(r"\s*(\\begin\{thebibliography\})", r"\n\n\1", body)
    body = re.sub(r"(\\end\{thebibliography\})\s*", r"\1\n\n", body)
    for chunk in split_chunks(_headings_apart(modern_fonts(body))):
        chunk, comment_lines = _take_comments(chunk)
        for lines in comment_lines:
            read = read_comment_lines(lines, time)
            if read:
                pending_comments.append(read)
        # IEEE's control entry: the template writes its own.
        text = re.sub(r"\\bstctlcite\{[^{}]*\}", "", chunk).strip()
        # A heading's \label split from it: the heading's key.
        label = re.match(r"\\label\{([^{}]*)\}\s*", text)
        if label and blocks and blocks[-1].type == "heading" and not blocks[-1].key:
            blocks[-1].key = label.group(1).strip()
            text = text[label.end() :].strip()
        spacing = _SPACING.match(text)
        if spacing and spacing.end():
            imported.found["spacing commands left out"] += 1
            text = text[spacing.end() :].strip()
        if not text:
            continue
        # Sciribe's own, read for the numbers only: {\setbox0=\vbox{\bibliography{…}}}.
        text = re.sub(r"\{\\setbox0=\\vbox\{(\\bibliography\{[^{}]*\})\}\}", r"\1", text)
        bibliography = re.match(
            r"(?:\\bibliographystyle\{[^{}]*\}\s*|\\bibliography\{[^{}]*\}\s*"
            r"|\\printbibliography(?:\[[^\]]*\])?\s*)+",
            text,
        )
        if bibliography:
            references_at = len(blocks)
            text = text[bibliography.end() :].strip()
            if not text:
                continue
        if text.startswith("\\begin{thebibliography}"):
            references_at = len(blocks)
            continue
        text = figures.rewrite(text)
        block = figure_block(text, figures, taken)
        if block is None:
            run_in = re.match(r"\\(sub)?paragraph\*?\s*\{", text)
            if run_in:
                end = _group(text, run_in.end() - 1)
                heading, rest = text[run_in.end() : end - 1], text[end:].strip()
                try:
                    block = parse_chunk(f"\\textbf{{{heading}.}} {rest}")
                except Unsupported:
                    block = None
                if block is not None and block.type == "paragraph":
                    imported.found["run-in headings"] += 1
                else:
                    block = None
            if block is None:
                try:
                    block = parse_chunk(text)
                except Unsupported:
                    block = Block("latex", source=text)
                if block.type == "paragraph" and _ONLY_COMMANDS.fullmatch(text):
                    block = Block("latex", source=text)  # \\vspace, \\label alone
        imported.found[block.type] += 1
        blocks.append(block)
        for comment, words in pending_comments:
            if comment_text(block, comment.id, words or _words(block)):
                document.comments.append(comment)
                imported.found["comments"] += 1
        pending_comments = []
    imported.found["reference list"] = 1 if references_at >= 0 else 0
    return blocks


# Spacing the template sets: left out (\vspace{6pt}, \medskip, \noindent).
_SPACING = re.compile(
    r"(?:\s*\\(?:vspace|vskip|hspace|smallskip|medskip|bigskip|noindent|par"
    r"|centering|vfill|hfill)(?![A-Za-z@])\*?(?:\s*\{[^{}]*\}|\s*-?[\d.]+\s*(?:pt|em|ex|mm|cm|in)\b)?\s*)*"
)
# A chunk of commands only (\vspace{6pt}, \label{sec:intro}, \noindent), no text.
_ONLY_COMMANDS = re.compile(r"(?:\s*\\[A-Za-z@]+\*?(?:\s*\[[^\]]*\])?(?:\s*\{[^{}]*\})*\s*)+")
_SECTIONING = re.compile(r"\\(?:sub)*section\*?\s*(?:\[[^\]]*\])?\s*\{")


def _headings_apart(body: str) -> str:
    """Each heading (and a \\label right after it) on its own, apart from the text
    that follows on its line, so it reads as a heading."""
    out: list[str] = []
    last = 0
    for m in _SECTIONING.finditer(body):
        end = _group(body, m.end() - 1)
        label = re.match(r"\s*\\label\{[^{}]*\}", body[end:])
        if label:
            end += label.end()
        out += [body[last:end], "\n\n"]
        last = end
    out.append(body[last:])
    return "".join(out)


_OLD_FONTS = {
    "em": "\\emph", "it": "\\textit", "sl": "\\textit", "itshape": "\\textit",
    "bf": "\\textbf", "bfseries": "\\textbf", "sc": "\\textsc", "scshape": "\\textsc",
    "tt": "\\texttt", "ttfamily": "\\texttt", "rm": "", "normalfont": "", "sf": "\\textsf",
}  # fmt: skip
_OLD_FONT = re.compile(r"\{\\(" + "|".join(_OLD_FONTS) + r")(?![A-Za-z])\s*")
# Display maths inside a paragraph: a block of its own, the text around it paragraphs.
_DISPLAY = re.compile(
    r"\\begin\{(equation|align|gather|multline|eqnarray)(\*?)\}.*?\\end\{\1\2\}"
    r"|(?<!\\)\\\[.*?\\\]",
    re.S,
)
_LIST_ENV = re.compile(r"\\(begin|end)\{(itemize|enumerate|description)\}")


def modern_fonts(text: str) -> str:
    """LaTeX 2.09's font switches ({\\em x}, {\\bf x}) as the commands the Word view
    reads (\\emph{x}, \\textbf{x}); TeX's quotes as typographic ones; each list
    apart from the paragraph around it."""
    out: list[str] = []
    last = 0
    for m in _OLD_FONT.finditer(text):
        if m.start() < last:
            continue
        end = _group(text, m.start())
        inner = modern_fonts(text[m.end() : end - 1])
        command = _OLD_FONTS[m.group(1)]
        made = f"{command}{{{inner}}}" if command else inner
        before = text[: m.start()].rstrip(" ")
        if re.search(r"(?:\\[A-Za-z@]+\*?|[\]}])$", before):
            made = "{" + made + "}"  # a command's argument (\\mbox{\\bf x}): kept a group
        out += [text[last : m.start()], made]
        last = end
    out.append(text[last:])
    text = "".join(out)
    # ``quotes'' in pairs only, so a prime in maths ($f''$) stays.
    text = re.sub(r"``([^`'$]{0,400}?)''", "\u201c\\1\u201d", text)
    depth = 0

    def apart(m: re.Match[str]) -> str:
        nonlocal depth
        if m.group(1) == "begin":
            depth += 1
            return ("\n\n" if depth == 1 else "") + m.group(0)
        depth -= 1
        return m.group(0) + ("\n\n" if depth == 0 else "")

    text = _LIST_ENV.sub(apart, text)
    # A list's layout options (\begin{itemize}[topsep=6pt]): the template's.
    text = re.sub(r"(\\begin\{(?:itemize|enumerate|description)\})\[[^\]]*\]", r"\1", text)
    return _DISPLAY.sub(lambda m: "\n\n" + m.group(0) + "\n\n", text)


def _words(block: Block) -> str:
    for spans in block.span_lists():
        text = "".join(s.text for s in spans if not s.latex).strip()
        if text:
            return " ".join(text.split()[:6])
    return ""


def sciribe_mark(document: Document) -> str:
    """The line Sciribe's LaTeX export starts with, read back at import."""
    data = sciribe_marker(document)
    return "%% Sciribe: " + json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def zip_of(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return out.getvalue()
