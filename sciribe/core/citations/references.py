"""The paper's references (PLAN.md §3, step 1a), kept as CSL-JSON: what citeproc-js
draws citations and the References list from. BibTeX, RIS and CSL-JSON are read here
(step 1a-2), and BibTeX is written here for LaTeX, so the preview and export need no
window.

A reference read from BibTeX keeps that entry (`custom.bibtex`) and is written back
as it was until it is edited, so a LaTeX user's own fields and markup survive.
Keys: an imported key is kept; a reference without one gets smith2021deep (first
author's surname, year, first significant word of the title), with a, b… on a clash.
"""

from __future__ import annotations

import codecs
import json
import re
import unicodedata
from dataclasses import dataclass, field

import latexcodec  # noqa: F401  (registers the "ulatex" codec)
from pybtex.database import Entry, Person
from pybtex.database.input.bibtex import Parser

from sciribe.core.text import tx

# BibTeX entry types and CSL's (CSL 1.0.2).
_TO_CSL = {
    "article": "article-journal",
    "inproceedings": "paper-conference",
    "conference": "paper-conference",
    "proceedings": "book",
    "book": "book",
    "booklet": "pamphlet",
    "inbook": "chapter",
    "incollection": "chapter",
    "phdthesis": "thesis",
    "mastersthesis": "thesis",
    "thesis": "thesis",
    "techreport": "report",
    "report": "report",
    "manual": "book",
    "unpublished": "manuscript",
    "patent": "patent",
    "dataset": "dataset",
    "software": "software",
    "online": "webpage",
    "electronic": "webpage",
    "www": "webpage",
    "misc": "document",
}
_TO_BIBTEX = {
    "article-journal": "article",
    "article": "article",
    "article-magazine": "article",
    "article-newspaper": "article",
    "paper-conference": "inproceedings",
    "book": "book",
    "pamphlet": "booklet",
    "chapter": "incollection",
    "thesis": "phdthesis",
    "report": "techreport",
    "manuscript": "unpublished",
    "patent": "patent",
    "dataset": "misc",
    "software": "misc",
    "webpage": "misc",
    "document": "misc",
}
# BibTeX fields read as CSL text variables.
_TEXT = {
    "title": "title",
    "booktitle": "container-title",
    "journal": "container-title",
    "series": "collection-title",
    "volume": "volume",
    "edition": "edition",
    "publisher": "publisher",
    "address": "publisher-place",
    "doi": "DOI",
    "url": "URL",
    "isbn": "ISBN",
    "issn": "ISSN",
    "note": "note",
    "abstract": "abstract",
    "chapter": "chapter-number",
}
_MONTHS = {
    m: i + 1
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    )
}
_STOP = {
    "a", "an", "the", "on", "of", "in", "for", "and", "to", "with", "toward", "towards",
    "from", "via", "at", "by", "is", "are", "using", "into", "about", "how", "what", "why",
}  # fmt: skip


@dataclass
class ReadResult:
    items: list[dict] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # worded for the user


# Reading ---------------------------------------------------------------------


def _plain(value: str) -> str:
    """A BibTeX field as plain Unicode text: accents decoded, braces gone."""
    try:
        text = codecs.decode(value, "ulatex")
    except Exception:  # an odd command: keep the text as it is
        text = value
    text = text.replace("{", "").replace("}", "").replace("~", " ")
    return re.sub(r"\s+", " ", text).strip()


def _person(person: Person) -> dict:
    last = " ".join(person.last_names)
    first = " ".join(person.first_names + person.middle_names)
    if not first and last.startswith("{") and last.endswith("}"):
        return {"literal": _plain(last)}  # {World Health Organization}
    out = {"family": _plain(last)}
    if first:
        out["given"] = _plain(first)
    if person.prelast_names:
        out["non-dropping-particle"] = _plain(" ".join(person.prelast_names))
    if person.lineage_names:
        out["suffix"] = _plain(" ".join(person.lineage_names))
    return out


def _date(fields) -> dict | None:
    year = re.search(r"\d{4}", fields.get("year", "") or fields.get("date", ""))
    if not year:
        return None
    parts = [int(year.group())]
    month = (fields.get("month", "") or "").strip().lower()[:3]
    if month.isdigit() or month in _MONTHS:
        number = int(month) if month.isdigit() else _MONTHS[month]
        if 1 <= number <= 12:
            parts.append(number)
    return {"date-parts": [parts]}


def _item(key: str, entry: Entry, written: str = "") -> dict:
    kind = entry.type.lower()
    fields = {k.lower(): v for k, v in entry.fields.items()}
    item: dict = {"id": key, "type": _TO_CSL.get(kind, "document")}
    for name, variable in _TEXT.items():
        if fields.get(name):
            item.setdefault(variable, _plain(fields[name]))
    if fields.get("pages"):
        item["page"] = _plain(fields["pages"]).replace("–", "-").replace("--", "-")
    if fields.get("number"):
        item["issue" if kind == "article" else "number"] = _plain(fields["number"])
    for name in ("school", "institution", "organization"):
        if fields.get(name) and "publisher" not in item:
            item["publisher"] = _plain(fields[name])
    if kind == "mastersthesis":
        item["genre"] = "Master's thesis"
    elif kind == "phdthesis":
        item["genre"] = "PhD thesis"
    for role in ("author", "editor"):
        if entry.persons.get(role):
            item[role] = [_person(p) for p in entry.persons[role]]
    issued = _date(fields)
    if issued:
        item["issued"] = issued
    item["custom"] = {"bibtex": written or _entry_text(key, entry)}
    return item


def _entry_text(key: str, entry: Entry) -> str:
    """An entry written from what pybtex read: its values as they were (pybtex's own
    writer doubles the backslash in values it quotes, so `\\&` became a line break)."""
    lines = [f"@{entry.type}{{{key},"]
    for role, people in entry.persons.items():
        lines.append(f"  {role} = {{{' and '.join(str(p) for p in people)}}},")
    lines += [f"  {name} = {{{value}}}," for name, value in entry.fields.items()]
    return "\n".join(lines).rstrip(",") + "\n}"


_ENTRY_START = re.compile(r"@\s*([A-Za-z]+)\s*([{(])\s*([^,\s{}()]+)\s*,")


def _as_written(text: str) -> dict[str, str]:
    """Each entry's text as written in the paste or file, by its key (lower case),
    so it goes back into the paper's .bib exactly so."""
    found: dict[str, str] = {}
    for match in _ENTRY_START.finditer(text):
        if match.group(1).lower() in ("comment", "string", "preamble"):
            continue
        parens = match.group(2) == "("
        depth, i = 0 if parens else 1, match.end()
        while i < len(text):
            ch = text[i]
            if ch == "\\":
                i += 2
                continue
            depth += {"{": 1, "}": -1}.get(ch, 0)
            if (depth == 0 and not parens) or (parens and depth == 0 and ch == ")"):
                found.setdefault(match.group(3).lower(), text[match.start() : i + 1])
                break
            i += 1
    return found


def _problem(exc: Exception, text: str, first_line: int = 1) -> str:
    lineno = getattr(exc, "lineno", None)
    if lineno:
        line = text.splitlines()[lineno - 1].strip() if lineno <= len(text.splitlines()) else ""
        return tx("sources.the_bibtex_could_not_be", lineno=first_line + lineno - 1, line=line[:60])
    return tx("sources.the_bibtex_could_not_be_2", exc=exc)


def _blocks(text: str, kind: str) -> list[str]:
    """Each @string{…} (or other `kind`) block in the text, braces balanced."""
    out = []
    for match in re.finditer(rf"@\s*{kind}\s*\{{", text, re.I):
        depth, i = 1, match.end()
        while i < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        out.append(text[match.start() : i])
    return out


def _entry_by_entry(text: str, exc: Exception) -> ReadResult:
    """BibTeX with a broken entry: each entry read on its own (with the file's @string
    definitions), so the broken ones are named and the rest come in."""
    result = ReadResult()
    starts = [m.start() for m in _ENTRY_START.finditer(text)]
    if not starts:
        result.problems.append(_problem(exc, text))
        return result
    chunks = [text[a:b] for a, b in zip(starts, [*starts[1:], len(text)], strict=True)]
    shared = "\n".join(_blocks(text, "string")) + "\n"
    for start, chunk in zip(starts, chunks, strict=True):
        first_line = text.count("\n", 0, start) + 1
        try:
            data = Parser(strict=False).parse_string(shared + chunk)
        except Exception as error:
            lines = shared.count("\n")
            if getattr(error, "lineno", None):
                error.lineno -= lines
            result.problems.append(_problem(error, chunk, first_line))
            continue
        written = _as_written(chunk)
        for key, entry in data.entries.items():
            result.items.append(_item(key, entry, written.get(key.lower(), "")))
    return result


def from_bibtex(text: str) -> ReadResult:
    """The references in BibTeX text (a pasted entry or a .bib file)."""
    result = ReadResult()
    if not text.strip():
        return result
    try:
        data = Parser(strict=False).parse_string(text)
    except Exception as exc:  # a broken entry: the others read one by one (step 5a)
        return _entry_by_entry(text, exc)
    written = _as_written(text)
    for key, entry in data.entries.items():
        result.items.append(_item(key, entry, written.get(key.lower(), "")))
    if not result.items:
        result.problems.append(tx("sources.no_references_were_found_in"))
    return result


# Keys ------------------------------------------------------------------------


def _ascii(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]", "", folded).lower()


def make_key(item: dict, taken: set[str]) -> str:
    """smith2021deep, with a, b… added when it is taken."""
    people = item.get("author") or item.get("editor") or []
    first = people[0] if people else {}
    name = _ascii(first.get("family") or first.get("literal", "").split(" ")[0]) or "anon"
    parts = (item.get("issued") or {}).get("date-parts") or [[]]
    year = str(parts[0][0]) if parts and parts[0] else ""
    words = [_ascii(w) for w in re.split(r"[\s\-:]+", item.get("title", ""))]
    word = next((w for w in words if w and w not in _STOP), "")
    base = f"{name}{year}{word}"
    key, n = base, 0
    while key in taken:
        key = base + _suffix(n)
        n += 1
    return key


def _suffix(n: int) -> str:
    letters = ""
    n += 1
    while n:
        n, rest = divmod(n - 1, 26)
        letters = chr(ord("a") + rest) + letters
    return letters


def _same_paper(a: dict, b: dict) -> bool:
    """The same paper: the same DOI, or the same title and year."""
    doi_a, doi_b = (a.get("DOI") or "").lower(), (b.get("DOI") or "").lower()
    if doi_a and doi_b:
        return doi_a == doi_b
    title_a, title_b = _ascii(a.get("title", "")), _ascii(b.get("title", ""))
    return bool(title_a) and title_a == title_b and _year(a) == _year(b)


def _year(item: dict) -> str:
    parts = (item.get("issued") or {}).get("date-parts") or [[]]
    return str(parts[0][0]) if parts and parts[0] else ""


@dataclass
class Merged:
    """References merged in (step 5a): the paper's references after, and what
    happened, for the summary."""

    references: list[dict]
    added: int = 0
    filled: int = 0  # already there: only their empty fields filled in
    renamed: list[tuple[str, str]] = field(default_factory=list)  # (its key, the key given)
    duplicates: list[tuple[str, str]] = field(default_factory=list)  # (new key, existing key)


def _different_paper(a: dict, b: dict) -> bool:
    """Clearly not the same paper: different DOIs, or different titles."""
    doi_a, doi_b = (a.get("DOI") or "").lower(), (b.get("DOI") or "").lower()
    if doi_a and doi_b:
        return doi_a != doi_b
    title_a, title_b = _ascii(a.get("title", "")), _ascii(b.get("title", ""))
    return bool(title_a and title_b) and title_a not in title_b and title_b not in title_a


def _filled(have: dict, new: dict) -> dict:
    """`have` with the empty fields `new` has (decided 2026-12-15: importing again
    never replaces what is there). Filled in, its BibTeX is written from it again."""
    out = dict(have)
    for name, value in new.items():
        if name in ("id", "custom") or value in (None, "", [], {}):
            continue
        if out.get(name) in (None, "", [], {}):
            out[name] = value
    if out != have and (have.get("custom") or {}).get("bibtex"):
        custom = {k: v for k, v in have["custom"].items() if k != "bibtex"}
        out.pop("custom")
        if custom:
            out["custom"] = custom
    return out


def merge_into(existing: list[dict], new: list[dict]) -> Merged:
    """The paper's references with `new` merged in. A reference already there (the
    same key, or without a key the same paper by DOI, or title and year) only has its
    empty fields filled in. A key taken by another paper gets a, b…; the same paper
    under another key is added and named as a possible duplicate (Tidy up merges it)."""
    out = list(existing)
    where = {r["id"]: i for i, r in enumerate(out)}
    result = Merged(out)

    def fill(index: int, item: dict) -> None:
        filled = _filled(out[index], item)
        if filled != out[index]:
            out[index] = filled
            result.filled += 1

    for item in new:
        item = dict(item)
        key = item.get("id")
        if not key:
            same = next((i for i, r in enumerate(out) if _same_paper(r, item)), None)
            if same is not None:
                fill(same, item)
                continue
            item["id"] = make_key(item, set(where))
        elif key in where:
            if not _different_paper(out[where[key]], item):
                fill(where[key], item)
                continue
            n = 0
            while key + _suffix(n) in where:
                n += 1
            item["id"] = key + _suffix(n)
            result.renamed.append((key, item["id"]))
        else:
            same = next((r for r in out if _same_paper(r, item)), None)
            if same:
                result.duplicates.append((key, same["id"]))
        where[item["id"]] = len(out)
        out.append(item)
        result.added += 1
    return result


def merge(existing: list[dict], new: list[dict]) -> tuple[list[dict], int, int]:
    """merge_into's (references, added, filled in)."""
    result = merge_into(existing, new)
    return result.references, result.added, result.filled


# RIS (EndNote, Mendeley, Zotero, databases) ------------------------------------

_RIS_TYPES = {
    "JOUR": "article-journal",
    "JFULL": "article-journal",
    "EJOUR": "article-journal",
    "MGZN": "article-magazine",
    "NEWS": "article-newspaper",
    "CONF": "paper-conference",
    "CPAPER": "paper-conference",
    "BOOK": "book",
    "EBOOK": "book",
    "EDBOOK": "book",
    "CHAP": "chapter",
    "ECHAP": "chapter",
    "THES": "thesis",
    "RPRT": "report",
    "ELEC": "webpage",
    "WEB": "webpage",
    "DATA": "dataset",
    "COMP": "software",
    "PAT": "patent",
    "UNPB": "manuscript",
    "MANSCPT": "manuscript",
    "GEN": "document",
}
_RIS_LINE = re.compile(r"^([A-Z][A-Z0-9])  -(?: (.*))?$")


def _ris_name(text: str) -> dict:
    """ "Smith, John", "Smith, J.", "Smith, John, Jr." or one name."""
    parts = [p.strip() for p in text.split(",")]
    if len(parts) == 1:
        return {"literal": parts[0]}
    out = {"family": parts[0], "given": parts[1]} if parts[1] else {"family": parts[0]}
    if len(parts) > 2 and parts[2]:
        out["suffix"] = parts[2]
    return out


def _ris_item(tags: list[tuple[str, str]]) -> dict | None:
    item: dict = {}
    first = {}
    for tag, value in tags:
        first.setdefault(tag, value)
    item["type"] = _RIS_TYPES.get(first.get("TY", ""), "document")
    authors = [_ris_name(v) for t, v in tags if t in ("AU", "A1") and v]
    editors = [_ris_name(v) for t, v in tags if t in ("A2", "ED") and v]
    if authors:
        item["author"] = authors
    if editors:
        item["editor"] = editors
    title = first.get("TI") or first.get("T1")
    if title:
        item["title"] = title
    container = first.get("T2") or first.get("JF") or first.get("JO") or first.get("BT")
    if not container:
        container = first.get("JA") or first.get("J2")
    if container and container != title:
        item["container-title"] = container
    when = first.get("PY") or first.get("Y1") or first.get("DA") or ""
    found = re.match(r"(\d{4})(?:[/-](\d{1,2}))?", when)
    if found:
        parts = [int(found.group(1))]
        if found.group(2) and 1 <= int(found.group(2)) <= 12:
            parts.append(int(found.group(2)))
        item["issued"] = {"date-parts": [parts]}
    simple = {
        "VL": "volume",
        "IS": "issue",
        "PB": "publisher",
        "CY": "publisher-place",
        "AB": "abstract",
        "N1": "note",
        "ET": "edition",
    }
    for tag, variable in simple.items():
        if first.get(tag):
            item[variable] = first[tag]
    start, end = first.get("SP", ""), first.get("EP", "")
    if start:
        item["page"] = f"{start}-{end}" if end and end != start else start
    if first.get("DO"):
        item["DOI"] = re.sub(r"^https?://(dx\.)?doi\.org/", "", first["DO"], flags=re.I)
    if first.get("UR"):
        item["URL"] = first["UR"]
    number = first.get("SN", "")
    if number:
        digits = re.sub(r"[^0-9Xx]", "", number)
        item["ISBN" if len(digits) in (10, 13) else "ISSN"] = number
    return item if item.get("title") or item.get("author") else None


def from_ris(text: str) -> ReadResult:
    """The references in RIS text: TY starts one, ER ends it."""
    result = ReadResult()
    tags: list[tuple[str, str]] = []
    last = ""
    for raw in text.replace("\ufeff", "").splitlines():
        line = raw.rstrip()
        match = _RIS_LINE.match(line)
        if match:
            last, value = match.group(1), (match.group(2) or "").strip()
            if last == "TY":
                tags = []
            if last == "ER":
                item = _ris_item(tags)
                if item:
                    result.items.append(item)
                tags = []
                continue
            tags.append((last, value))
        elif line.strip() and tags:  # a long value going on to the next line
            tags[-1] = (tags[-1][0], f"{tags[-1][1]} {line.strip()}")
    if tags:  # a last reference without ER
        item = _ris_item(tags)
        if item:
            result.items.append(item)
    if not result.items:
        result.problems.append(tx("sources.no_references_were_found_in"))
    return result


# EndNote's tagged format (Google Scholar's "EndNote", EndNote's own export) -----

_ENDNOTE_TYPES = {
    "Journal Article": "JOUR",
    "Magazine Article": "MGZN",
    "Newspaper Article": "NEWS",
    "Conference Paper": "CPAPER",
    "Conference Proceedings": "CONF",
    "Book": "BOOK",
    "Edited Book": "EDBOOK",
    "Book Section": "CHAP",
    "Thesis": "THES",
    "Report": "RPRT",
    "Web Page": "ELEC",
    "Dataset": "DATA",
    "Computer Program": "COMP",
    "Patent": "PAT",
    "Unpublished Work": "UNPB",
    "Manuscript": "MANSCPT",
}
# EndNote's tags as the RIS tags they mean, so one reader makes both into CSL-JSON
_ENDNOTE_TAGS = {
    "A": "AU",
    "E": "A2",
    "T": "TI",
    "J": "T2",
    "B": "T2",
    "D": "PY",
    "8": "DA",
    "V": "VL",
    "N": "IS",
    "I": "PB",
    "C": "CY",
    "X": "AB",
    "Z": "N1",
    "7": "ET",
    "U": "UR",
    "R": "DO",
    "@": "SN",
}
_ENDNOTE_LINE = re.compile(r"^%([0-9A-Z@!#$&()*+\]^~><?|])\s(.*)$")


def _endnote_item(tags: list[tuple[str, str]]) -> dict | None:
    ris: list[tuple[str, str]] = []
    for tag, value in tags:
        if tag == "0":
            ris.append(("TY", _ENDNOTE_TYPES.get(value, "GEN")))
        elif tag == "P":
            start, _, end = value.replace("–", "-").partition("-")
            ris += [("SP", start.strip()), ("EP", end.strip())]
        elif tag in _ENDNOTE_TAGS:
            ris.append((_ENDNOTE_TAGS[tag], value))
    return _ris_item(ris)


def from_endnote(text: str) -> ReadResult:
    """The references in EndNote's tagged text: %0 (or a blank line) starts one."""
    result = ReadResult()
    records: list[list[tuple[str, str]]] = [[]]
    for raw in text.replace("\ufeff", "").splitlines():
        line = raw.rstrip()
        match = _ENDNOTE_LINE.match(line)
        if match:
            if match.group(1) == "0" and records[-1]:
                records.append([])
            records[-1].append((match.group(1), match.group(2).strip()))
        elif not line.strip():
            if records[-1]:
                records.append([])
        elif records[-1]:  # a long value going on to the next line
            tag, value = records[-1][-1]
            records[-1][-1] = (tag, f"{value} {line.strip()}")
    for tags in records:
        item = _endnote_item(tags) if tags else None
        if item:
            result.items.append(item)
    if not result.items:
        result.problems.append(tx("sources.no_references_were_found_in"))
    return result


# CSL-JSON (Zotero's and others' export, citeproc's own) ----------------------

_KEY = re.compile(r"^[A-Za-z][A-Za-z0-9_:.\-]*$")


def _csl_date(issued: object) -> dict | None:
    """A CSL date as numeric date-parts: strings ("2020") made numbers, and a raw or
    literal date ("1973-05", "May 1973") read for its year and, when ISO, its month."""
    if not isinstance(issued, dict):
        return None
    parts = issued.get("date-parts")
    if parts and isinstance(parts, list) and isinstance(parts[0], list):
        numbers = [int(p) for p in parts[0][:3] if str(p).strip().isdigit()]
        return {"date-parts": [numbers]} if numbers else None
    text = str(issued.get("raw") or issued.get("literal") or "")
    iso = re.match(r"\s*(\d{4})(?:-(\d{1,2}))?", text)
    if iso:
        return {"date-parts": [[int(n) for n in iso.groups() if n]]}
    year = re.search(r"\d{4}", text)
    return {"date-parts": [[int(year.group())]]} if year else None


def from_csl_json(text: str) -> ReadResult:
    """The references in CSL-JSON: a list of items, or one. An item's id is kept as
    its key when it can be one (Zotero's are URLs or numbers: those get a key)."""
    result = ReadResult()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        result.problems.append(tx("sources.the_csl_json_could_not", msg=exc.msg, lineno=exc.lineno))
        return result
    items = data if isinstance(data, list) else [data]
    for raw in items:
        if not isinstance(raw, dict) or not (raw.get("title") or raw.get("author")):
            continue
        item = {k: v for k, v in raw.items() if k != "custom"}
        key = str(item.get("id", ""))
        item["id"] = key if _KEY.match(key) and not key.isdigit() else ""
        issued = _csl_date(item.get("issued"))
        if issued:
            item["issued"] = issued
        else:
            item.pop("issued", None)
        item.setdefault("type", "document")
        result.items.append(item)
    if not result.items:
        result.problems.append(tx("sources.no_references_were_found_in"))
    return result


# Any of them -----------------------------------------------------------------

FORMATS = tx("sources.bibtex_ris_endnote_or_csl")
_READERS = {"bibtex": from_bibtex, "ris": from_ris, "endnote": from_endnote}


def _pieces(text: str) -> dict[str, str]:
    """The text split by format, for a paste that mixes them (an EndNote record from
    one site, a BibTeX entry from another). Each piece keeps every line's place (the
    others' lines left blank), so a problem's line number is the paste's."""
    lines = text.splitlines()
    kinds: list[str] = []
    mode, depth = "bibtex", 0
    for line in lines:
        if depth <= 0:
            if line.startswith("TY  - "):
                mode = "ris"
            elif _ENDNOTE_LINE.match(line) and mode != "ris":
                mode = "endnote"
            elif re.match(r"\s*@\s*[A-Za-z]+\s*[{(]", line):
                mode = "bibtex"
        kinds.append(mode)
        if mode == "bibtex":
            depth += line.count("{") - line.count("}")
        elif mode == "ris" and re.match(r"^ER  -", line):
            mode = "bibtex"
    return {
        kind: "\n".join(line if k == kind else "" for line, k in zip(lines, kinds, strict=True))
        for kind in _READERS
        if kind in kinds
    }


def is_entries(text: str) -> bool:
    """Whether the text is references in a format (BibTeX, RIS, EndNote, CSL-JSON),
    not a DOI, title or written reference to look up."""
    body = text.lstrip("\ufeff").strip()
    return bool(body) and (
        body[0] in "[{"
        or bool(re.search(r"^TY  - ", body, re.MULTILINE))
        or bool(re.search(r"^%0 ", body, re.MULTILINE))
        or bool(re.search(r"@\s*[A-Za-z]+\s*[{(]\s*[^,\s{}()]+\s*,", body))
    )


def read_references(text: str) -> ReadResult:
    """References in BibTeX, RIS, EndNote's tagged format or CSL-JSON, whichever the
    text is; a paste may mix the first three."""
    body = text.lstrip("\ufeff").strip()
    if not body:
        return ReadResult()
    if body[0] in "[{":
        return from_csl_json(body)
    result = ReadResult()
    for kind, piece in _pieces(body).items():
        if kind == "bibtex" and not re.search(r"@\s*[A-Za-z]+\s*[{(]", piece):
            continue  # only text around the other formats
        found = _READERS[kind](piece)
        result.items += found.items
        none = tx("sources.no_references_were_found_in")
        result.problems += [p for p in found.problems if p != none]
    if not result.items and not result.problems:
        result.problems.append(tx("sources.no_references_were_found_in_2", formats=FORMATS))
    return result


# Writing ---------------------------------------------------------------------

_SPECIAL = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def _tex(text: str) -> str:
    return "".join(_SPECIAL.get(ch, ch) for ch in str(text))


def _title(text: str) -> str:
    """A title for BibTeX: acronyms and names with inner capitals (DNA, iPhone) kept
    as written; the style decides the rest's case."""
    return re.sub(r"\S*[A-Z]\S*[A-Z]\S*|\S+[A-Z]\S*", lambda m: "{" + m.group() + "}", _tex(text))


def _name(person: dict) -> str:
    if "literal" in person:
        return "{" + _tex(person["literal"]) + "}"
    family = " ".join(p for p in (person.get("non-dropping-particle"), person.get("family")) if p)
    parts = [_tex(family)]
    if person.get("suffix"):
        parts.append(_tex(person["suffix"]))
    if person.get("given"):
        parts.append(_tex(person["given"]))
    return ", ".join(parts)


def _written(item: dict) -> str:
    kind = _TO_BIBTEX.get(item.get("type", ""), "misc")
    if kind == "phdthesis" and "master" in item.get("genre", "").lower():
        kind = "mastersthesis"
    fields: list[tuple[str, str]] = []
    for role in ("author", "editor"):
        if item.get(role):
            fields.append((role, " and ".join(_name(p) for p in item[role])))
    if item.get("title"):
        fields.append(("title", _title(item["title"])))
    container = item.get("container-title")
    if container:
        fields.append(("journal" if kind == "article" else "booktitle", _tex(container)))
    parts = (item.get("issued") or {}).get("date-parts") or [[]]
    if parts and parts[0]:
        fields.append(("year", str(parts[0][0])))
        if len(parts[0]) > 1:
            fields.append(("month", str(parts[0][1])))
    simple = [
        ("volume", "volume"),
        ("issue", "number"),
        ("number", "number"),
        ("edition", "edition"),
        ("collection-title", "series"),
        ("publisher-place", "address"),
        ("ISBN", "isbn"),
        ("ISSN", "issn"),
        ("note", "note"),
    ]
    for variable, name in simple:
        if item.get(variable) and name not in dict(fields):
            fields.append((name, _tex(item[variable])))
    if item.get("publisher"):
        holder = {"phdthesis": "school", "mastersthesis": "school", "techreport": "institution"}
        fields.append((holder.get(kind, "publisher"), _tex(item["publisher"])))
    if item.get("page"):
        fields.append(("pages", _tex(item["page"]).replace("-", "--")))
    if item.get("DOI"):
        fields.append(("doi", item["DOI"]))
    if item.get("URL"):
        fields.append(("url", item["URL"]))
    body = ",\n".join(f"  {name} = {{{value}}}" for name, value in fields)
    return f"@{kind}{{{item['id']},\n{body}\n}}"


def to_bibtex(items: list[dict]) -> str:
    """The references as a .bib file: each as it was read, unless it was edited."""
    entries = []
    for item in items:
        kept = (item.get("custom") or {}).get("bibtex")
        entries.append(kept if kept else _written(item))
    return "\n\n".join(entries) + ("\n" if entries else "")
