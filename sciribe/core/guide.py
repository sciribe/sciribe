"""The user guide (PLAN.md §2.5.3): one Markdown file per chapter in
text/<language>/guide/, named NN-slug.md so they sort in order. Read by Help → User guide
and built into sciribe.org/guide (tools/site/build_guide.py).

A chapter: `# Title`, a short introduction, then `## Task` sections with their steps.
A link `guide:slug` or `guide:slug#task` points at another chapter or task."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sciribe.core.text import FOLDER, LANGUAGE


@dataclass(frozen=True)
class Task:
    title: str
    body: str  # Markdown
    anchor: str


@dataclass(frozen=True)
class Chapter:
    slug: str
    title: str
    intro: str  # Markdown
    tasks: list[Task] = field(default_factory=list)


def anchor(title: str) -> str:
    """A task's id in links: lower case, words joined by hyphens."""
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def parse(slug: str, text: str) -> Chapter:
    title, intro, tasks = "", [], []
    task, lines = "", []

    def close() -> None:
        if task:
            tasks.append(Task(task, "\n".join(lines).strip(), anchor(task)))

    for line in text.splitlines():
        if line.startswith("## "):
            close()
            task, lines = line[3:].strip(), []
        elif line.startswith("# ") and not title:
            title = line[2:].strip()
        elif task:
            lines.append(line)
        else:
            intro.append(line)
    close()
    return Chapter(slug, title, "\n".join(intro).strip(), tasks)


def chapters(language: str = LANGUAGE) -> list[Chapter]:
    """The chapters in order."""
    folder = FOLDER / language / "guide"
    found = []
    for path in sorted(folder.glob("[0-9][0-9]-*.md")):
        found.append(parse(path.stem[3:], path.read_text("utf-8")))
    return found


def matches(chapter: Chapter, task: Task, search: str) -> bool:
    """Every word of the search in the task, its chapter's title (case ignored)."""
    text = f"{chapter.title} {task.title} {task.body}".lower()
    return all(word in text for word in search.lower().split())


GUIDE_LINK = re.compile(r'href="guide:([a-z0-9-]+)(?:#([a-z0-9-]+))?"')


def site_links(page_html: str, prefix: str = "") -> str:
    """For the website: `guide:chapter#task` links in built HTML as links to its pages."""

    def page(m: re.Match) -> str:
        task = f"#{m.group(2)}" if m.group(2) else ""
        return f'href="{prefix}{m.group(1)}.html{task}"'

    return GUIDE_LINK.sub(page, page_html)
