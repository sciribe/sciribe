"""Reading the authors back from the LaTeX view (PLAN.md §2.2.2, step 4).

Authors edited in the LaTeX view become form data again when the form would write
the same LaTeX (spacing aside); otherwise they stay as written by hand, so nothing
the user typed is lost. Details the template doesn't print (corresponding author,
funding note …) and the kept-but-empty details come from the earlier form data,
matched by name; affiliations keep their ids, and equal ones are shared.
"""

from __future__ import annotations

import re
from dataclasses import replace

from sciribe.core.document.model import Affiliation, Author, Block, Span, new_id
from sciribe.core.text import tx

from .parser import Unsupported, _parse_inline, _read_group
from .templates import Template
from .writer import authors_to_latex, place_text

_AUTHOR = re.compile(r"\\author\s*(?:\[[^\]]*\])?\s*\{")
# IEEEtran's author blocks, or the General templates' (step 7b-1).
_NAME = re.compile(r"\\(?:IEEEauthorblockN|scauthorname)\s*\{")
_PLACE = re.compile(r"\\(?:IEEEauthorblockA|scauthorplace)\s*\{")
_ORCID = re.compile(r"\s*(?:\\,)?\s*\\orcidlink\s*\{([^{}]*)\}\s*\Z")
_ITALIC = re.compile(r"\A\\textit\s*\{")


def _split_top(text: str, separator: re.Pattern[str]) -> list[str]:
    """Split at `separator` where it is outside braces."""
    parts: list[str] = []
    depth = 0
    start = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and depth == 0:
            m = separator.match(text, i)
            if m:
                parts.append(text[start:i])
                start = i = m.end()
                continue
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        i += 1
    parts.append(text[start:])
    return parts


def _plain(latex: str) -> str:
    """Text without formatting; formatted text can't go in the form."""
    plain = Span("").format()
    spans = _parse_inline(latex)
    if any(s.format() != plain or s.label for s in spans):
        raise Unsupported(tx("latex.formatted_author_text"))
    return "".join(s.text for s in spans).strip()


def _normal(latex: str) -> str:
    """LaTeX compared without spacing differences."""
    latex = latex.replace("\\,", "")
    latex = re.sub(r"\s+", " ", latex)
    return re.sub(r"\s*(\\\\|\\and\b|[{}])\s*", r"\1", latex).strip()


_AND = re.compile(r"\\and\b")
_BREAK = re.compile(r"\\\\")


def _read_author(part: str) -> tuple[str, str, list[tuple[str, ...]], str]:
    """(name, orcid, affiliations as (department, organisation, city, country), email)."""
    part = part.strip()
    name_match = _NAME.match(part)
    if not name_match:
        raise Unsupported(tx("latex.no_author_name"))
    name_latex, rest = _read_group(part, name_match.end() - 1)
    orcid = ""
    found = _ORCID.search(name_latex)
    if found:
        orcid = found.group(1).strip()
        name_latex = name_latex[: found.start()]
    name = _plain(name_latex)
    rest = rest.strip()
    lines: list[str] = []
    if rest:
        place_match = _PLACE.match(rest)
        if not place_match:
            raise Unsupported(tx("latex.text_after_the_author_s"))
        inner, after = _read_group(rest, place_match.end() - 1)
        if after.strip():
            raise Unsupported(tx("latex.text_after_the_author_s_2"))
        lines = [line.strip() for line in _split_top(inner, _BREAK) if line.strip()]
    email = ""
    if lines and not _ITALIC.match(lines[-1]) and "@" in lines[-1]:
        email = _plain(lines.pop())
    places: list[tuple[str, ...]] = []
    italic: list[str] = []
    for line in lines:
        m = _ITALIC.match(line)
        if m:
            inside, after = _read_group(line, m.end() - 1)
            if after.strip():
                raise Unsupported(tx("latex.text_after_an_italic_line"))
            italic.append(_plain(inside))
            if len(italic) > 2:
                raise Unsupported(tx("latex.more_than_two_italic_lines"))
            continue
        where = _plain(line)
        city, _, country = where.rpartition(", ")
        places.append((*_italics(italic), city if city else where, country if city else ""))
        italic = []
    if italic:
        places.append((*_italics(italic), "", ""))
    return name, orcid, places, email


_THANKS = re.compile(r"\\thanks\s*\{")
_MEMBERSHIP = re.compile(r"~?\\IEEEmembership\s*\{")
_NAME_SEPARATOR = re.compile(r",\s*and\s+|\s+and\s+|,\s*")


def _split_names(text: str) -> list[str]:
    """A journal's line of names split at ", ", " and ", ", and ", outside braces."""
    parts, depth, start, i = [], 0, 0, 0
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif depth == 0 and (m := _NAME_SEPARATOR.match(text, i)):
            parts.append(text[start:i])
            start = i = m.end()
            continue
        i += 1
    parts.append(text[start:])
    return [p.strip() for p in parts if p.strip()]


def _read_journal(inner: str) -> list[tuple[str, str, str]]:
    """(name, orcid, membership) of each author in an IEEE journal's line of names
    (step 7c-1); the footnotes after it are checked by writing them again."""
    at = _THANKS.search(inner)
    line = (inner[: at.start()] if at else inner).strip().rstrip("%").strip()
    out: list[tuple[str, str, str]] = []
    for token in _split_names(line):
        member = _MEMBERSHIP.match(token)
        if member:
            if not out:
                raise Unsupported(tx("latex.a_membership_without_a_name"))
            inside, after = _read_group(token, member.end() - 1)
            if after.strip():
                raise Unsupported(tx("latex.text_after_a_membership"))
            name, orcid, _ = out[-1]
            out[-1] = (name, orcid, _plain(inside))
            continue
        orcid = ""
        found = _ORCID.search(token)
        if found:
            orcid, token = found.group(1).strip(), token[: found.start()]
        out.append((_plain(token), orcid, ""))
    return out


_ACM_PART = re.compile(r"\s*\\(author|orcid|affiliation|email)\s*\{")
_ACM_PLACE = re.compile(r"\s*\\(institution|department|city|country)\s*\{")


def _read_acm(text: str) -> list[tuple[str, str, list[tuple[str, ...]], str]]:
    """(name, orcid, affiliations, email) of each author as acmart takes them (step
    7c-2): \\author, then \\orcid, an \\affiliation per place and \\email."""
    read: list[tuple[str, str, list[tuple[str, ...]], str]] = []
    rest = text
    while m := _ACM_PART.match(rest):
        inner, rest = _read_group(rest, m.end() - 1)
        kind = m.group(1)
        if kind == "author":
            read.append((_plain(inner), "", [], ""))
            continue
        if not read:
            raise Unsupported(tx("latex.a_detail_before_the_first"))
        name, orcid, places, email = read[-1]
        if kind == "orcid":
            orcid = _plain(inner)
        elif kind == "email":
            email = _plain(inner)
        else:
            parts: dict[str, str] = {}
            inside = inner
            while p := _ACM_PLACE.match(inside):
                value, inside = _read_group(inside, p.end() - 1)
                if p.group(1) in parts:
                    raise Unsupported(tx("latex.a_part_of_an_affiliation"))
                parts[p.group(1)] = _plain(value)
            if inside.strip():
                raise Unsupported(tx("latex.other_text_in_an_affiliation"))
            places = [
                *places,
                tuple(parts.get(k, "") for k in ("department", "institution", "city", "country")),
            ]
        read[-1] = (name, orcid, places, email)
    if rest.strip() or not read:
        raise Unsupported(tx("latex.other_text_among_the_authors"))
    return read


_COMMAND = re.compile(r"\s*\\([A-Za-z]+)\s*(\[[^\]]*\])?\s*\{")
_INST = re.compile(r"\\(inst|orcidID)\s*\{")


def _commands(text: str) -> list[tuple[str, str, str]]:
    """(name, [option], {argument}) of each command in a run of commands."""
    out = []
    rest = text
    while m := _COMMAND.match(rest):
        inner, rest = _read_group(rest, m.end() - 1)
        out.append((m.group(1), (m.group(2) or "")[1:-1], inner))
    if rest.strip():
        raise Unsupported(tx("latex.other_text_among_the_authors"))
    return out


def _place_from_text(text: str, old_places: list[Affiliation]) -> tuple[str, ...]:
    """(department, organisation, city, country) of an affiliation written on one line:
    an earlier one written the same, else read from its commas."""
    for old in old_places:
        if place_text(old) == text:
            return (old.department, old.organisation, old.city, old.country)
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if len(parts) >= 4:
        return (parts[0], ", ".join(parts[1:-2]), parts[-2], parts[-1])
    if len(parts) == 3:
        return ("", parts[0], parts[1], parts[2])
    if len(parts) == 2:
        return ("", parts[0], "", parts[1])
    return ("", text.strip(), "", "")


def _numbers(option: str) -> list[int]:
    return [int(n) for n in option.replace(" ", "").split(",") if n]


def _read_lncs(text: str, old_authors: list[Author], old_places: list[Affiliation]):
    """(name, orcid, affiliations, email) of each author as llncs takes them (step
    7d-1): the names with \\inst{} and \\orcidID{}; the institutes, each with the emails
    of the authors it is the first of, in their order; an institute of an email alone
    is an author's with no place."""
    commands = {name: arg for name, _, arg in _commands(text)}
    if set(commands) - {"author", "authorrunning", "institute"} or "author" not in commands:
        raise Unsupported(tx("latex.other_commands_among_the_authors"))
    read = []
    for part in _split_top(commands["author"], _AND):
        part = part.strip()
        insts, orcid = [], ""
        while m := _INST.search(part):
            inner, after = _read_group(part, m.end() - 1)
            if m.group(1) == "inst":
                insts = _numbers(_plain(inner))
            else:
                orcid = _plain(inner)
            part = part[: m.start()] + after
        read.append([_plain(part), orcid, insts, ""])
    places: list[tuple[str, ...] | None] = []
    for n, institute in enumerate(_split_top(commands.get("institute", ""), _AND), 1):
        if not institute.strip():
            continue
        lines = _split_top(institute, _BREAK)
        # An institute of emails alone holds the email of an author with no place.
        alone = not _plain(re.sub(r"\\email\s*\{[^{}]*\}|,", "", lines[0])).strip()
        places.append(None if alone else _place_from_text(_plain(lines[0]), old_places))
        emails = []
        for line in lines if alone else lines[1:]:
            for found in re.finditer(r"\\email\s*\{([^{}]*)\}", line):
                emails.append(_plain(found.group(1)))
        firsts = [r for r in read if r[2] and r[2][0] == n]
        for email in emails:
            known = next(
                (r for r in firsts if not r[3] and _email_of(r[0], old_authors) == email), None
            )
            target = known or next((r for r in firsts if not r[3]), None)
            if target is None:
                raise Unsupported(tx("latex.an_email_without_its_author"))
            target[3] = email
    out = []
    for name, orcid, insts, email in read:
        if not insts:
            email = _email_of(name, old_authors)  # not printed without an institute
        if any(not 1 <= i <= len(places) for i in insts):
            raise Unsupported(tx("latex.an_institute_number_with_no"))
        mine = [places[i - 1] for i in insts if places[i - 1] is not None]
        out.append((name, orcid, mine, email))
    return out


def _read_numbered(text: str, old_places: list[Affiliation]):
    """(name, orcid, affiliations, email) of each author in Sciribe's look-alikes (steps
    7d-2, 7d-3): the names with \\inst{} and \\email{}; the affiliations in \\institute."""
    commands = {name: arg for name, _, arg in _commands(text)}
    if set(commands) - {"author", "institute"} or "author" not in commands:
        raise Unsupported(tx("latex.other_commands_among_the_authors"))
    places = [
        _place_from_text(_plain(p), old_places)
        for p in _split_top(commands.get("institute", ""), _AND)
        if p.strip()
    ]
    out = []
    for part in _split_top(commands["author"], _AND):
        part = part.strip()
        insts, email = [], ""
        while m := _INST_EMAIL.search(part):
            inner, after = _read_group(part, m.end() - 1)
            if m.group(1) == "inst":
                insts = _numbers(_plain(inner))
            else:
                email = _plain(inner)
            part = part[: m.start()] + after
        if any(not 1 <= i <= len(places) for i in insts):
            raise Unsupported(tx("latex.an_affiliation_number_with_no"))
        out.append((_plain(part), "", [places[i - 1] for i in insts], email))
    return out


_INST_EMAIL = re.compile(r"\\(inst|email)\s*\{")


def _email_of(name: str, old_authors: list[Author]) -> str:
    return next((a.email or "" for a in old_authors if a.name == name), "")


_KEY_VALUE = re.compile(r"\s*([a-z]+)\s*=\s*\{")


def _read_elsevier(text: str, old_places: list[Affiliation]):
    """(name, orcid, affiliations, email) of each author as elsarticle takes them (step
    7d-1): \\author[numbers]{name}, \\ead{email}, \\affiliation[number]{key=value}."""
    authors: list[list] = []
    places: dict[int, tuple[str, ...]] = {}
    for name, option, arg in _commands(text):
        if name == "author":
            orcid = ""
            found = _ORCID.search(arg)
            if found:
                orcid, arg = found.group(1).strip(), arg[: found.start()]
            authors.append([_plain(arg), orcid, _numbers(option), ""])
        elif name == "ead" and authors and not option:
            authors[-1][3] = _plain(arg)
        elif name == "affiliation" and option.strip().isdigit():
            values: dict[str, str] = {}
            rest = arg
            while m := _KEY_VALUE.match(rest):
                value, rest = _read_group(rest, m.end() - 1)
                values[m.group(1)] = _plain(value)
                rest = rest.lstrip().removeprefix(",")
            if rest.strip() or set(values) - {"organization", "city", "country"}:
                raise Unsupported(tx("latex.an_affiliation_the_form_can"))
            organisation = values.get("organization", "")
            known = next(
                (
                    (o.department, o.organisation)
                    for o in old_places
                    if ", ".join(x for x in (o.department, o.organisation) if x) == organisation
                ),
                ("", organisation),
            )
            places[int(option)] = (*known, values.get("city", ""), values.get("country", ""))
        else:
            raise Unsupported(tx("latex.other_commands_among_the_authors"))
    out = []
    for name, orcid, numbers, email in authors:
        if any(n not in places for n in numbers):
            raise Unsupported(tx("latex.an_affiliation_number_with_no"))
        out.append((name, orcid, [places[n] for n in numbers], email))
    return out


def _read_separate(text: str, old_places: list[Affiliation]):
    """(name, orcid, affiliations, email) of each author written as \\author{name},
    \\scplace{affiliation}…, \\scemail{email} (a class's own, the sample's form)."""
    authors: list[list] = []
    for name, option, arg in _commands(text):
        if name == "author" and not option:
            authors.append([_plain(arg), "", [], ""])
        elif name == "scplace" and authors:
            authors[-1][2].append(_place_from_text(_plain(arg), old_places))
        elif name == "scemail" and authors:
            authors[-1][3] = _plain(arg)
        else:
            raise Unsupported(tx("latex.other_commands_among_the_authors"))
    return [tuple(a) for a in authors]


def _italics(italic: list[str]) -> tuple[str, str]:
    """(department, organisation): one italic line is the organisation."""
    return (italic[0], italic[1]) if len(italic) == 2 else ("", italic[0] if italic else "")


def read_authors(
    source: str,
    old_authors: list[Author],
    old_places: list[Affiliation],
    template: Template | None = None,
) -> tuple[list[Author], list[Affiliation]] | None:
    """The form data for `source` (an \\author{…} chunk), or None if the form can't
    write it the same way."""
    text = source.strip()
    match = _AUTHOR.match(text)
    if not match:
        return None
    try:
        if template is not None and template.author_style == "acm":
            read = _read_acm(text)
            return _form_data(read, text, old_authors, old_places, template)
        if template is not None and template.author_style == "lncs":
            read = _read_lncs(text, old_authors, old_places)
            return _form_data(read, text, old_authors, old_places, template)
        if template is not None and template.author_style == "elsevier":
            read = _read_elsevier(text, old_places)
            return _form_data(read, text, old_authors, old_places, template)
        if template is not None and template.author_style == "numbered":
            read = _read_numbered(text, old_places)
            return _form_data(read, text, old_authors, old_places, template)
        if template is not None and template.author_style == "separate":
            read = _read_separate(text, old_places)
            return _form_data(read, text, old_authors, old_places, template)
        inner, rest = _read_group(text, match.end() - 1)
        if rest.strip():
            return None
        if template is not None and template.author_style == "journal":
            return _journal_authors(_read_journal(inner), text, old_authors, old_places, template)
        parts = [p for p in _split_top(inner, _AND) if p.strip()]
        read = [_read_author(p) for p in parts]
    except Unsupported:
        return None
    return _form_data(read, text, old_authors, old_places, template)


def _form_data(
    read: list[tuple[str, str, list[tuple[str, ...]], str]],
    text: str,
    old_authors: list[Author],
    old_places: list[Affiliation],
    template: Template | None,
) -> tuple[list[Author], list[Affiliation]] | None:
    """The form data for authors read from the LaTeX, if the form writes them the same."""

    def same_place(old: Affiliation, place: tuple[str, ...]) -> bool:
        department, organisation, city, country = place
        if (old.city, old.country) != (city, country):
            where = ", ".join(p for p in (old.city, old.country) if p)
            if where != ", ".join(p for p in (city, country) if p):
                return False
        if (old.department, old.organisation) == (department, organisation):
            return True
        # One italic line: it may have been the department.
        return not department and (old.department, old.organisation) == (organisation, "")

    places: list[Affiliation] = []
    unused_old = list(old_places)
    unused_authors = list(old_authors)
    authors: list[Author] = []
    for name, orcid, read_places, email in read:
        ids = []
        for place in read_places:
            known = next((p for p in places if same_place(p, place)), None)
            if known is None:
                old = next((p for p in unused_old if same_place(p, place)), None)
                if old is not None:
                    unused_old.remove(old)
                    known = old
                else:
                    known = Affiliation(new_id("a"), *place)
                places.append(known)
            ids.append(known.id)
        old_author = next((a for a in unused_authors if a.name == name), None)
        if old_author is not None:
            unused_authors.remove(old_author)
            author = replace(old_author)
        else:
            author = Author(name=name)
        author.name = name
        author.email = email or ("" if author.email == "" else None)
        author.orcid = orcid or ("" if author.orcid == "" else None)
        kept_places = author.affiliations is not None
        author.affiliations = ids if ids or kept_places else None
        authors.append(author)

    written = authors_to_latex(Block("authors", authors=authors, affiliations=places), template)
    if _normal(written) != _normal(text):
        return None
    return authors, places


def _journal_authors(
    read: list[tuple[str, str, str]],
    text: str,
    old_authors: list[Author],
    old_places: list[Affiliation],
    template: Template,
) -> tuple[list[Author], list[Affiliation]] | None:
    """The form data for an IEEE journal's authors: names, ORCIDs and memberships read
    from the line; each author's affiliations and email kept from the form, so the
    footnotes must be as the form writes them (else the authors stay as written)."""
    unused = list(old_authors)
    authors: list[Author] = []
    for name, orcid, membership in read:
        old = next((a for a in unused if a.name == name), None)
        if old is not None:
            unused.remove(old)
            author = replace(old)
        else:
            author = Author(name=name)
        author.name = name
        author.orcid = orcid or ("" if author.orcid == "" else None)
        author.membership = membership or ("" if author.membership == "" else None)
        authors.append(author)
    used = {i for a in authors for i in a.affiliations or []}
    places = [p for p in old_places if p.id in used]
    written = authors_to_latex(Block("authors", authors=authors, affiliations=places), template)
    if _normal(written) != _normal(text):
        return None
    return authors, places
