"""The author form (PLAN.md §2.2.2, mockup/OpeningFields.html): one author's name and
the details they keep, out of those the template can print, and their affiliations.
Several authors can share an affiliation; editing it changes it for all of them.
"""

from __future__ import annotations

import copy
from typing import Any

from nicegui import ui

from sciribe.core.document.model import AUTHOR_DETAILS, new_id
from sciribe.core.latex.templates import Template
from sciribe.core.text import tx
from sciribe.ui.safe import q
from sciribe.ui.theme import HtmlButton, Text, menu_item

DETAIL_LABELS = {
    "email": tx("authors.email"),
    "orcid": tx("authors.orcid"),
    "membership": tx("authors.membership"),
    "affiliations": tx("authors.affiliations"),
    "corresponding": tx("authors.corresponding_author"),
    "equal": tx("authors.equal_contribution"),
    "funding": tx("authors.funding_note"),
}
DETAIL_PLACEHOLDERS = {
    "email": "name@university.edu",
    "orcid": "0000-0002-1825-0097",
    "membership": tx("authors.member_ieee"),
    "funding": tx("authors.supported_by"),
}
PLACE_PARTS = [
    ("department", tx("authors.department")),
    ("organisation", tx("authors.organisation")),
    ("city", tx("authors.city")),
    ("country", tx("authors.country")),
]


def _kept(author: dict[str, Any], key: str) -> bool:
    value = author.get(key)
    return value is not None and value is not False


def _blank_place(place: dict[str, Any]) -> bool:
    return not any(str(place.get(k) or "").strip() for k, _ in PLACE_PARTS)


def _lower(label: str) -> str:
    return label if label.isupper() else label.lower()  # "ORCID" stays as it is


def _listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def details_note(template: Template) -> str:
    """What the template prints for an author, and what it has no place for."""
    kept = [_lower(DETAIL_LABELS[k]) for k in template.author_details]
    note = tx("authors.prints_the_name", name=template.name)
    note += tx("authors.and", names=_listed(kept).replace(" or ", " and ")) if kept else ""
    note += tx("authors.keep_only_the_details_you")
    missing = [_lower(DETAIL_LABELS[k]) for k in AUTHOR_DETAILS if k not in template.author_details]
    if missing:
        note += tx("authors.it_has_no_place_for", missing=_listed(missing))
    return note


def prune(data: dict[str, Any]) -> dict[str, Any]:
    """Drops blank affiliations from authors, and affiliations no author has."""
    places = {p["id"]: p for p in data.get("affiliations", [])}
    for author in data.get("authors", []):
        if isinstance(author.get("affiliations"), list):
            author["affiliations"] = [
                i for i in author["affiliations"] if i in places and not _blank_place(places[i])
            ]
    used = {i for a in data.get("authors", []) for i in (a.get("affiliations") or [])}
    data["affiliations"] = [p for p in data.get("affiliations", []) if p["id"] in used]
    return data


async def edit_author(
    template: Template, data: dict[str, Any], index: int
) -> dict[str, Any] | None:
    """Opens the form for author `index` (-1: a new one). Returns the authors' new
    data, or None if nothing changed."""
    data = copy.deepcopy(data or {})
    data.setdefault("authors", [])
    data.setdefault("affiliations", [])
    places: list[dict[str, Any]] = data["affiliations"]
    is_new = index < 0 or index >= len(data["authors"])
    if is_new:
        author: dict[str, Any] = {"name": ""}
        for key in template.author_details_start:
            author[key] = [] if key == "affiliations" else ""
        if "affiliations" in template.author_details_start:
            place = {"id": new_id("a"), **{k: "" for k, _ in PLACE_PARTS}}
            places.append(place)
            author["affiliations"] = [place["id"]]
    else:
        author = data["authors"][index]
    allowed = [k for k in AUTHOR_DETAILS if k in template.author_details or _kept(author, k)]

    def others_with(place_id: str) -> list[str]:
        return [
            a.get("name") or tx("authors.another_author")
            for a in data["authors"]
            if a is not author and place_id in (a.get("affiliations") or [])
        ]

    with ui.dialog() as dialog, ui.card().classes("sc-author-form"):
        Text("h2", tx("authors.add_author") if is_new else tx("authors.edit_author"))
        ui.label(details_note(template)).classes("sc-author-form-note")
        body = ui.element("div").classes("sc-author-form-body")
        error = ui.label("").classes("sc-author-form-error")
        error.visible = False

        def remove_detail(key: str) -> None:
            author[key] = False if key in ("corresponding", "equal") else None
            draw()

        def add_detail(key: str) -> None:
            if key in ("corresponding", "equal"):
                author[key] = True
            elif key == "affiliations":
                author[key] = []
            else:
                author[key] = ""
            draw()

        def add_place(place_id: str | None) -> None:
            if place_id is None:
                place = {"id": new_id("a"), **{k: "" for k, _ in PLACE_PARTS}}
                places.append(place)
                place_id = place["id"]
            author.setdefault("affiliations", [])
            if author["affiliations"] is None:
                author["affiliations"] = []
            author["affiliations"].append(place_id)
            draw()

        def drop_place(place_id: str) -> None:
            author["affiliations"] = [i for i in author["affiliations"] if i != place_id]
            draw()

        def remove_button(title: str, action) -> None:
            HtmlButton("✕", action, classes="tb sc-author-x", tooltip=title).props(
                f'aria-label="{q(title)}"'
            )

        def draw() -> None:
            body.clear()
            with body:
                with ui.element("div").classes("sc-author-row"):
                    ui.label(tx("authors.name"))
                    name = (
                        ui.input(value=author.get("name", ""), placeholder=tx("authors.full_name"))
                        .props("dense outlined autofocus")
                        .classes("sc-author-name-input")
                    )
                    name.on_value_change(lambda e: author.__setitem__("name", e.value or ""))
                    ui.element("span")
                for key in allowed:
                    if not _kept(author, key) or key == "affiliations":
                        continue
                    label = DETAIL_LABELS[key]
                    with ui.element("div").classes("sc-author-row"):
                        ui.label(label)
                        if key in ("corresponding", "equal"):
                            ui.label(tx("common.yes"))
                        else:
                            box = ui.input(
                                value=author.get(key) or "",
                                placeholder=DETAIL_PLACEHOLDERS.get(key, ""),
                            ).props("dense outlined")
                            box.on_value_change(
                                lambda e, k=key: author.__setitem__(k, e.value or "")
                            )
                        remove_button(
                            tx("authors.remove_for_this_author", label=_lower(label)),
                            lambda k=key: remove_detail(k),
                        )
                if _kept(author, "affiliations") and "affiliations" in allowed:
                    with ui.element("div").classes("sc-author-places"):
                        with ui.element("div").classes("sc-author-places-head"):
                            ui.label(tx("authors.affiliations"))
                            remove_button(
                                tx("authors.remove_affiliations_for_this_author"),
                                lambda: remove_detail("affiliations"),
                            )
                        by_id = {p["id"]: p for p in places}
                        for place_id in author.get("affiliations") or []:
                            place = by_id.get(place_id)
                            if not place:
                                continue
                            with ui.element("div").classes("sc-author-form-place"):
                                with ui.element("div").classes("sc-author-form-parts"):
                                    for part, part_label in PLACE_PARTS:
                                        box = ui.input(
                                            value=place.get(part, ""), placeholder=part_label
                                        ).props("dense outlined")
                                        box.on_value_change(
                                            lambda e, p=place, k=part: p.__setitem__(
                                                k, e.value or ""
                                            )
                                        )
                                remove_button(
                                    tx("authors.remove_this_affiliation_for_this"),
                                    lambda i=place_id: drop_place(i),
                                )
                                shared = others_with(place_id)
                                if shared:
                                    ui.label(
                                        tx(
                                            "authors.shared_with_changes_apply_to",
                                            names=_listed(shared).replace(" or ", " and "),
                                        )
                                    ).classes("sc-author-shared")
                        mine = set(author.get("affiliations") or [])
                        others = [p for p in places if p["id"] not in mine and not _blank_place(p)]
                        with HtmlButton(tx("authors.add_affiliation"), classes="tb link"):
                            with ui.menu().classes("sc-menu"):
                                for p in others:
                                    menu_item(
                                        ", ".join(
                                            v
                                            for v in (p.get(k, "").strip() for k, _ in PLACE_PARTS)
                                            if v
                                        ),
                                        lambda i=p["id"]: add_place(i),
                                    )
                                menu_item(tx("authors.new_affiliation"), lambda: add_place(None))
                missing = [k for k in allowed if not _kept(author, k)]
                if missing:
                    with HtmlButton(tx("authors.add_detail"), classes="tb link"):
                        with ui.menu().classes("sc-menu"):
                            for key in missing:
                                menu_item(DETAIL_LABELS[key], lambda k=key: add_detail(k))

        def done() -> None:
            if not (author.get("name") or "").strip():
                error.text = tx("authors.type_the_author_s_name")
                error.visible = True
                return
            author["name"] = author["name"].strip()
            if is_new:
                data["authors"].append(author)
            dialog.submit(prune(data))

        def remove_author() -> None:
            data["authors"].remove(author)
            dialog.submit(prune(data))

        draw()
        with ui.element("div").classes("sc-author-form-bar"):
            if not is_new:
                HtmlButton(tx("authors.remove_author"), remove_author, classes="btn sc-danger")
            ui.element("span").classes("grow")
            HtmlButton(tx("common.cancel"), lambda: dialog.submit(None), classes="btn")
            HtmlButton(tx("common.done"), done, classes="pri")
    dialog.on("hide", dialog.delete)
    return await dialog
