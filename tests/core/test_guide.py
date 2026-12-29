import importlib.util
import re
from pathlib import Path

import pytest

from sciribe.core.guide import anchor, chapters, matches, parse, site_links

ROOT = Path(__file__).resolve().parents[2]
# The website is kept out of the public repo (tools/mirror): its check is skipped there.
NO_SITE = pytest.mark.skipif(not (ROOT / "site").is_dir(), reason="no website in this copy")


def test_a_chapter_has_a_title_an_introduction_and_tasks() -> None:
    chapter = parse("write", "# Write\n\nYou write here.\n\n## Add a heading\n\n1. Type.\n")
    assert (chapter.slug, chapter.title, chapter.intro) == ("write", "Write", "You write here.")
    assert [(t.title, t.body, t.anchor) for t in chapter.tasks] == [
        ("Add a heading", "1. Type.", "add-a-heading")
    ]


def test_anchors_and_search() -> None:
    assert anchor("Undo a change (one step)") == "undo-a-change-one-step"
    chapter = parse("ai", "# Set up AI\n\n## Add a key\n\nPaste the key.\n")
    task = chapter.tasks[0]
    assert matches(chapter, task, "ai paste") and not matches(chapter, task, "zotero")


def test_guide_links_become_website_links() -> None:
    page = '<a href="guide:set-up-ai#add-a-key">x</a> <a href="guide:write">y</a>'
    assert site_links(page, "guide/") == (
        '<a href="guide/set-up-ai.html#add-a-key">x</a> <a href="guide/write.html">y</a>'
    )


def test_the_chapters_read() -> None:
    found = chapters()
    assert found and all(c.title and c.tasks for c in found)
    assert len({c.slug for c in found}) == len(found)


def test_every_guide_link_points_at_a_chapter_and_task() -> None:
    found = {c.slug: {t.anchor for t in c.tasks} for c in chapters()}
    texts = [c.intro + "".join(t.body for t in c.tasks) for c in chapters()]
    texts.append((ROOT / "sciribe/assets/text/en/FAQ.md").read_text("utf-8"))
    for text in texts:
        for slug, task in re.findall(r"\(guide:([a-z0-9-]+)(?:#([a-z0-9-]+))?\)", text):
            assert slug in found, slug
            assert not task or task in found[slug], f"{slug}#{task}"


@NO_SITE
def test_the_website_pages_are_built_from_the_guide_files() -> None:
    spec = importlib.util.spec_from_file_location("build_guide", ROOT / "tools/site/build_guide.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    folder = ROOT / "site/guide"
    pages = module.build()
    assert sorted(p.name for p in folder.glob("*.html")) == sorted(pages)
    for name, text in pages.items():
        assert (folder / name).read_text("utf-8") == text, (
            "run: uv run python tools/site/build_guide.py"
        )
    assert (ROOT / "site/sitemap.xml").read_text("utf-8") == module.sitemap()
