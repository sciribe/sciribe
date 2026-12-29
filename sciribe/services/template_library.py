"""The user's own templates (PLAN.md §7.1, Phase 7 step 7b-2b): one JSON file each in
the Sciribe folder's `templates/`, {key, name, category, base, values}; a built-in
(`base`) with values of its own. A paper on one carries a copy, so it opens anywhere."""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from pathlib import Path

from sciribe.config.paths import app_dir
from sciribe.core.fileformat.sciribe_file import plain_values
from sciribe.core.latex.templates import TEMPLATES, Template, custom_extras, custom_template
from sciribe.core.text import tx

PREFIX = "user-"


def builtin_name(name: str) -> str | None:
    """The built-in template a name belongs to, if it does (case and spaces ignored)."""
    wanted = " ".join(name.split()).casefold()
    for t in TEMPLATES.values():
        if wanted in (t.name.casefold(), t.choice_name.casefold()):
            return t.choice_name
    return None


class TemplateLibrary:
    def __init__(self, folder: Path | None = None) -> None:
        self._folder = folder

    @property
    def folder(self) -> Path:
        return self._folder or app_dir() / "templates"

    def all(self) -> list[dict]:
        """The saved templates, by name; damaged files skipped."""
        out = []
        if not self.folder.is_dir():
            return out
        for path in self.folder.glob(f"{PREFIX}*.json"):
            try:
                data = json.loads(path.read_text("utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(data, dict) and data.get("key") == path.stem and data.get("name"):
                data["values"] = plain_values(data.get("values"))
                out.append(
                    {k: data[k] for k in ("key", "name", "category", "base", "values") if k in data}
                    | custom_extras(data)
                )
        return sorted(out, key=lambda d: str(d["name"]).casefold())

    def get(self, key: str) -> dict | None:
        return next((d for d in self.all() if d["key"] == key), None)

    def template(self, key: str) -> Template | None:
        data = self.get(key)
        return custom_template(data) if data else None

    def by_name(self, name: str) -> dict | None:
        wanted = " ".join(name.split()).casefold()
        return next((d for d in self.all() if str(d["name"]).casefold() == wanted), None)

    def save(
        self,
        name: str,
        category: str,
        base: str,
        values: dict,
        key: str | None = None,
        extras: dict | None = None,
    ) -> dict:
        """Saved under `key` (overwriting it) or a new key; written safely. `extras`:
        what a template made from a file carries (its class's files, steps 7h–7l)."""
        data = {
            "key": key or f"{PREFIX}{uuid.uuid4().hex[:10]}",
            "name": " ".join(name.split()),
            "category": category,
            "base": base,
            "values": plain_values(
                {k: list(v) if isinstance(v, tuple) else v for k, v in values.items()}
            ),
            **custom_extras(extras or {}),
        }
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{data['key']}.json"
        fd, tmp = tempfile.mkstemp(dir=self.folder, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return data

    def update(self, key: str, *, name: str | None = None, category: str | None = None) -> dict:
        """A saved template renamed or moved to another category (step 7g)."""
        data = self.get(key)
        if data is None:
            raise KeyError(key)
        return self.save(
            name if name is not None else data["name"],
            category if category is not None else data["category"],
            data["base"],
            data.get("values") or {},
            key,
            custom_extras(data),
        )

    def delete(self, key: str) -> None:
        """A saved template deleted (step 7g); papers on it keep their copy."""
        if not key.startswith(PREFIX) or "/" in key or "\\" in key:
            raise KeyError(key)
        (self.folder / f"{key}.json").unlink(missing_ok=True)


def name_problem(library: TemplateLibrary, name: str, key: str | None = None) -> str:
    """Why a template can't have this name ("" when it can): not empty, not a built-in's,
    not another of the user's own (case and spaces ignored)."""
    typed = " ".join(name.split())
    if not typed:
        return tx("template_library.type_a_name")
    if len(typed) > 80:
        return tx("template_library.at_most_80_characters")
    taken = builtin_name(typed)
    if taken:
        return tx("template_library.is_a_built_in_template", taken=taken)
    other = library.by_name(typed)
    if other and other["key"] != key:
        return tx("template_library.you_have_a_template_named", name=other["name"])
    return ""
