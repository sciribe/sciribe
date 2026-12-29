"""The template's opening-field facts (PLAN.md §2.2.2, §7.1), as label and value, all
from the template definition. The template dialog shows them read-only; the template
form (Phase 8) edits the same fields.
"""

from __future__ import annotations

from sciribe.core.actions.suggest_abstract import length_text
from sciribe.core.actions.suggest_keywords import limit_text
from sciribe.core.document.model import AUTHOR_DETAILS
from sciribe.core.latex.templates import Template
from sciribe.core.text import tx
from sciribe.ui.dialogs.authors import DETAIL_LABELS, _listed, _lower


def _and(names: list[str]) -> str:
    text = _listed(names).replace(" or ", " and ") if names else ""
    return text[:1].upper() + text[1:]  # "ORCID" keeps its capitals


def opening_field_facts(t: Template) -> list[tuple[str, str]]:
    fields = list(t.opening_fields)
    keywords = next((f for f in fields if f.key == "keywords"), None)
    labelled = [f for f in fields if f.label_text]
    facts = [
        (
            tx("template_facts.fields_in_order"),
            " · ".join(f.name for f in fields) or tx("template_facts.none"),
        )
    ]
    if labelled:
        starts = "; ".join(f"{f.name} starts with “{f.label_text}”" for f in labelled)
        facts.append(
            (
                tx("template_facts.labels"),
                tx("template_facts.you_can_retype_or_delete", starts=starts),
            )
        )
    abstract = next((f for f in fields if f.key == "abstract"), None)
    if abstract:
        facts.append((tx("template_facts.abstract_length"), length_text(abstract.max_words)))
    if keywords:
        facts.append(
            (tx("template_facts.limit", name=keywords.name), limit_text(keywords.max_items))
        )
    if any(f.key == "authors" for f in fields):
        facts.append(
            (
                tx("template_facts.most_authors"),
                str(t.max_authors) if t.max_authors else tx("template_facts.none_stated"),
            )
        )
        printed = ["name", *(_lower(DETAIL_LABELS[k]) for k in t.author_details)]
        facts.append((tx("template_facts.author_details_printed"), _and(printed)))
        start = [_lower(DETAIL_LABELS[k]) for k in t.author_details_start]
        facts.append((tx("template_facts.a_new_author_starts_with"), _and(["name", *start])))
        missing = [_lower(DETAIL_LABELS[k]) for k in AUTHOR_DETAILS if k not in t.author_details]
        if missing:
            value = _and(missing)
            if t.author_details_reason:
                value += f" ({t.author_details_reason})"
            facts.append((tx("template_facts.not_printed"), value))
    return facts
