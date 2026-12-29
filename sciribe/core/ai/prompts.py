"""AI prompts as files (PLAN.md §10.2, §11.2): the shipped ones in
sciribe/defaults/prompts/, and the user's own versions, if any, in the settings
folder's prompts/ folder, which take their place."""

from __future__ import annotations

from dataclasses import dataclass
from importlib import resources
from pathlib import Path

import yaml

# Added to an action's instructions when the passage was selected in the LaTeX view
# (PLAN.md §2.4, step 10b). A result that breaks these rules is refused
# (core/latex/check.py).
LATEX_NOTE = (
    "The passage is LaTeX source from the paper. Work on its text and write your reply "
    "in LaTeX too. Keep every command, environment and piece of mathematics, and every "
    "\\cite, \\ref and \\label with its keys, exactly as they are; keep the braces "
    "balanced. Do not add packages or define new commands."
)

# The Word view's text with inline LaTeX pieces in it (step 10b-3).
PIECES_NOTE = (
    "The passage contains pieces of LaTeX, such as \\cite{…}, \\ref{…} or $…$. Keep each "
    "one exactly as it is, where it belongs in the sentence; write the rest as plain "
    "text, not LaTeX."
)


class PromptError(ValueError):
    """A prompt file is missing or can't be used."""


@dataclass(frozen=True)
class Prompt:
    system: str
    user: str  # with {context} and {selection}
    source: str  # "shipped" or the user's file
    # Used instead of `user` when nothing is selected (Ask at the cursor); may hold
    # {context} and {request}.
    at_cursor: str | None = None

    def render(self, *, selection: str, context: str, request: str = "", sources: str = "") -> str:
        block = f"About the paper, for context only:\n<<<\n{context}\n>>>" if context else ""
        template = self.user if selection.strip() or not self.at_cursor else self.at_cursor
        text = (
            template.replace("{context}", block)
            .replace("{request}", request.strip())
            .replace("{sources}", sources.strip())
            .replace("{selection}", selection.strip())
        )
        return text.strip()


def _parse(text: str, source: str) -> Prompt:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise PromptError(f"{source} is not valid YAML: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("system"), str):
        raise PromptError(f"{source} needs a 'system' text and a 'user' text.")
    user = data.get("user")
    # An action written from the whole paper (Suggest abstract) has no selection.
    if not isinstance(user, str) or ("{selection}" not in user and "{context}" not in user):
        raise PromptError(f"{source}: the 'user' text must contain {{selection}}.")
    at_cursor = data.get("at_cursor")
    if at_cursor is not None and not isinstance(at_cursor, str):
        raise PromptError(f"{source}: 'at_cursor' must be a text.")
    return Prompt(data["system"].strip(), user, source, at_cursor)


def load(key: str, user_folder: Path | None = None) -> Prompt:
    """The prompt for an action: the user's version if there is a usable one, otherwise
    the shipped one. A user's file that can't be used raises PromptError, so the
    mistake is shown rather than silently ignored."""
    if user_folder is not None:
        mine = user_folder / f"{key}.yaml"
        if mine.is_file():
            return _parse(mine.read_text("utf-8"), str(mine))
    try:
        text = (
            resources.files("sciribe.defaults")
            .joinpath("prompts", f"{key}.yaml")
            .read_text("utf-8")
        )
    except FileNotFoundError as exc:
        raise PromptError(f"There is no prompt for {key}.") from exc
    return _parse(text, "shipped")
