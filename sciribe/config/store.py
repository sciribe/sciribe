"""Settings in layers (PLAN.md §10.1): shipped defaults, then the user's files,
then environment variables.

- A user file holds only what the user changed. Writing keeps their comments.
- A value that is not valid is reported with its file and line, and the
  default is used for it; the rest of the file still applies.
- Environment variables: SCIRIBE_<FILE>__<KEY>, e.g. SCIRIBE_AI__MODEL or
  SCIRIBE_APP__NEW_DOCUMENTS__VIEW. A few short names are kept (ENV_ALIASES).
"""

from __future__ import annotations

import copy
import io
import os
from collections.abc import Mapping
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap
from ruamel.yaml.error import YAMLError

from .paths import config_dir
from .schema import FILES, VERSION

ENV_ALIASES = {
    "SCIRIBE_OLLAMA_HOST": ("ollama", ("host",)),
    "SCIRIBE_TECTONIC": ("export", ("tectonic",)),
}

HEADER = (
    "Sciribe settings: only what you changed. The shipped defaults, with notes,\n"
    "are in Sciribe's defaults folder. Edit here or in Settings.\n"
)

# Migrations from one format version to the next: {file: {from_version: function}}.
MIGRATIONS: dict[str, dict[int, Any]] = {}


# Settings no longer used that older files may have: removed with the first change.
_RETIRED: dict[str, tuple[tuple[str, ...], ...]] = {
    "app": (("templates", "ai_asked"),),  # 2026-12-22, Templates._older
}


@dataclass(frozen=True)
class SettingsError:
    file: str  # e.g. "ai.yaml"
    line: int | None  # counted from 1
    message: str

    def __str__(self) -> str:
        where = f"{self.file}, line {self.line}" if self.line else self.file
        return f"{where}: {self.message}"


def _yaml() -> YAML:
    yaml = YAML()  # round-trip: keeps comments and order
    yaml.indent(mapping=2, sequence=4, offset=2)
    return yaml


def _plain(data: Any) -> Any:
    if isinstance(data, Mapping):
        return {str(k): _plain(v) for k, v in data.items()}
    if isinstance(data, list):
        return [_plain(v) for v in data]
    return data


def _merge(base: dict, over: Mapping) -> dict:
    out = copy.deepcopy(base)
    for key, value in over.items():
        if isinstance(value, Mapping) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = _plain(value)
    return out


def _line(data: Any, path: tuple) -> int | None:
    """Line (from 1) of `path` in a round-trip YAML mapping, if known."""
    line = None
    for key in path:
        if not isinstance(data, CommentedMap) or key not in data:
            break
        line = data.lc.key(key)[0] + 1
        data = data[key]
    return line


def _get(data: Mapping, path: tuple) -> Any:
    for key in path:
        data = data[key]
    return data


def _drop(data: dict, path: tuple) -> bool:
    """Remove `path` from a plain dict; True if it was there."""
    for key in path[:-1]:
        if not isinstance(data.get(key), dict):
            return False
        data = data[key]
    return data.pop(path[-1], None) is not None if path else False


class SettingsStore:
    def __init__(self, folder: Path | None = None, environ: Mapping[str, str] | None = None):
        self.folder = folder or config_dir()
        self.environ = os.environ if environ is None else environ
        self.defaults = {name: self._read_default(name) for name in FILES}
        self.errors: list[SettingsError] = []
        self.from_env: dict[tuple[str, tuple], str] = {}  # (file, path) -> variable name
        self.values: dict[str, BaseModel] = {}
        self.reload()

    # Reading ---------------------------------------------------------------

    @staticmethod
    def _read_default(name: str) -> dict:
        text = resources.files("sciribe.defaults").joinpath(f"{name}.yaml").read_text("utf-8")
        return _plain(YAML(typ="safe").load(text))

    def path(self, name: str) -> Path:
        return self.folder / f"{name}.yaml"

    def _read_user(self, name: str) -> CommentedMap:
        path = self.path(name)
        if not path.exists():
            return CommentedMap()
        try:
            data = _yaml().load(path.read_text("utf-8"))
        except (OSError, YAMLError) as exc:
            mark = getattr(exc, "problem_mark", None)
            line = mark.line + 1 if mark else None
            self.errors.append(SettingsError(path.name, line, "could not be read; defaults used"))
            return CommentedMap()
        if data is None:
            return CommentedMap()
        if not isinstance(data, CommentedMap):
            self.errors.append(SettingsError(path.name, 1, "is not a list of settings"))
            return CommentedMap()
        return data

    def _migrate(self, name: str, data: dict) -> dict | None:
        version = data.get("version", VERSION)
        if not isinstance(version, int) or version > VERSION:
            self.errors.append(
                SettingsError(
                    f"{name}.yaml",
                    None,
                    f"was written by a newer Sciribe (version {version}); defaults used",
                )
            )
            return None
        while version < VERSION:
            data = MIGRATIONS[name][version](data)
            version += 1
        data["version"] = VERSION
        return data

    def _env(self, name: str) -> dict:
        prefix = f"SCIRIBE_{name.upper()}__"
        found: dict = {}
        items = [(k, v) for k, v in self.environ.items() if k.startswith(prefix)]
        items += [
            (var, self.environ[var])
            for var, (file, _) in ENV_ALIASES.items()
            if file == name and var in self.environ
        ]
        for var, value in items:
            if var in ENV_ALIASES:
                path = ENV_ALIASES[var][1]
            else:
                path = tuple(part.lower() for part in var[len(prefix) :].split("__"))
            target = found
            for key in path[:-1]:
                target = target.setdefault(key, {})
            target[path[-1]] = value
            self.from_env[(name, path)] = var
        return found

    def _load(self, name: str) -> BaseModel:
        model = FILES[name]
        user_raw = self._read_user(name)
        user = self._migrate(name, _plain(user_raw)) or {}
        env = self._env(name)
        layers = [(user, f"{name}.yaml", user_raw), (env, "environment", None)]
        while True:
            merged = self.defaults[name]
            for data, _, _ in layers:
                merged = _merge(merged, data)
            try:
                return model.model_validate(merged)
            except ValidationError as exc:
                dropped = False
                for err in exc.errors():
                    path = tuple(err["loc"])
                    for data, label, raw in reversed(layers):
                        if _drop(data, path):
                            line = _line(raw, path) if raw is not None else None
                            what = ".".join(map(str, path))
                            if err["type"] == "extra_forbidden":
                                message = f"unknown setting '{what}' is ignored"
                            else:
                                reason = err["msg"].removeprefix("Value error, ")
                                message = f"'{what}': {reason}; the default is used"
                            if label == "environment":
                                message += f" ({self.from_env.pop((name, path), 'environment')})"
                            self.errors.append(SettingsError(label, line, message))
                            dropped = True
                            break
                if not dropped:  # the shipped defaults themselves are wrong
                    raise

    def reload(self) -> None:
        self.errors = []
        self.from_env = {}
        self.values = {name: self._load(name) for name in FILES}

    # Using -----------------------------------------------------------------

    def get(self, name: str) -> Any:
        return self.values[name]

    def default(self, name: str, path: tuple) -> Any:
        return _get(self.defaults[name], path)

    def env_var(self, name: str, path: tuple) -> str | None:
        """The environment variable that sets this value for this session, if any."""
        return self.from_env.get((name, path))

    # Writing ---------------------------------------------------------------

    def set(self, name: str, path: tuple, value: Any) -> None:
        """Change one setting in the user's file; back to the default removes it.

        Raises ValueError (worded for the user) if the value is not allowed."""
        candidate = _merge(self.values[name].model_dump(), {})
        target = candidate
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        try:
            checked = FILES[name].model_validate(candidate)
        except ValidationError as exc:
            message = exc.errors()[0]["msg"].removeprefix("Value error, ")
            raise ValueError(message) from exc
        value = _get(checked.model_dump(), path)  # as cleaned by the validator

        data = self._read_user(name)
        if not data:
            data = CommentedMap()
            data.yaml_set_start_comment(HEADER)
        data["version"] = VERSION
        for *parents, key in _RETIRED.get(name, ()):
            # A setting no longer used, removed with the first change.
            holder = data
            for parent in parents:
                holder = holder.get(parent) if isinstance(holder, dict) else None
            if isinstance(holder, dict):
                holder.pop(key, None)
        if value == self.default(name, path):
            parents = [data]
            for key in path[:-1]:
                if not isinstance(parents[-1].get(key), CommentedMap):
                    break
                parents.append(parents[-1][key])
            else:
                parents[-1].pop(path[-1], None)
                for parent, key in zip(reversed(parents[:-1]), reversed(path[:-1]), strict=True):
                    if not parent[key]:
                        del parent[key]
        else:
            target = data
            for key in path[:-1]:
                if not isinstance(target.get(key), CommentedMap):
                    target[key] = CommentedMap()
                target = target[key]
            target[path[-1]] = value
        self._write(self.path(name), data)
        self.reload()

    @staticmethod
    def _write(path: Path, data: CommentedMap) -> None:
        """Write to a temporary file that then replaces the original (PLAN.md §2.6)."""
        path.parent.mkdir(parents=True, exist_ok=True)
        buffer = io.StringIO()
        _yaml().dump(data, buffer)
        temp = path.with_suffix(".yaml.tmp")
        temp.write_text(buffer.getvalue(), "utf-8")
        os.replace(temp, path)
