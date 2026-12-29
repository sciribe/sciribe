"""More styles… (PLAN.md §3, step 6b-1): the list searched here, a style downloaded and
kept, a journal's style that is another under its name, and the paper carrying it."""

import asyncio
import json

import httpx
import pytest

from sciribe.core.citations import more_styles
from sciribe.core.citations.styles import forget, paper_style, style_xml, styles

PARENT = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<style xmlns="http://purl.org/net/xbiblio/csl" class="in-text" version="1.0">\n'
    "  <info><title>Parent numbered</title>"
    '<category citation-format="numeric"/></info>\n'
    '  <citation><layout><text variable="citation-number"/></layout></citation>\n'
    "</style>\n"
)
DEPENDENT = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<style xmlns="http://purl.org/net/xbiblio/csl" version="1.0">\n'
    "  <info><title>Journal of Roots &amp; Soil</title>"
    '<link href="http://www.zotero.org/styles/parent-numbered" rel="independent-parent"/>'
    "</info>\n</style>\n"
)
INDEX = [
    {
        "title": "Journal of Roots & Soil",
        "name": "journal-of-roots",
        "categories": {"format": "numeric"},
    },
    {
        "title": "Roots",
        "titleShort": "RTS",
        "name": "roots",
        "categories": {"format": "author-date"},
    },
    {"title": "Parent numbered", "name": "parent-numbered", "categories": {"format": "numeric"}},
    {"title": "The Root Cell", "name": "the-root-cell", "categories": {"format": "numeric"}},
    {
        "title": "Root Cell Reports",
        "name": "root-cell-reports",
        "categories": {"format": "numeric"},
    },
    {"title": "Chicago notes", "name": "chicago-x", "categories": {"format": "note"}},
    {"title": "Bad", "name": "../evil", "categories": {"format": "numeric"}},
]


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("SCIRIBE_HOME", str(tmp_path))
    monkeypatch.setattr(more_styles, "_index", None)
    forget()
    yield tmp_path
    forget()


def server(asked: list[str]) -> httpx.MockTransport:
    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        assert request.headers["User-Agent"].startswith("Sciribe/")
        if request.url.path.endswith("styles.json"):
            return httpx.Response(200, text=json.dumps(INDEX))
        name = request.url.path.rsplit("/", 1)[-1]
        xml = {"journal-of-roots": DEPENDENT, "parent-numbered": PARENT}.get(name)
        return httpx.Response(200, text=xml) if xml else httpx.Response(404)

    return httpx.MockTransport(answer)


def test_the_list_is_kept_and_searched_here(home):
    asked: list[str] = []
    listed = asyncio.run(more_styles.index(server(asked)))
    assert [s.key for s in listed] == [
        "journal-of-roots",
        "roots",
        "parent-numbered",
        "the-root-cell",
        "root-cell-reports",
        "chicago-x",
    ]
    assert (home / "styles" / "index.json").exists()
    more_styles._index = None
    asyncio.run(more_styles.index(server(asked)))  # read from the settings folder
    assert len(asked) == 1
    found = more_styles.search(listed, "roots")
    assert [s.key for s in found] == ["roots", "journal-of-roots"]  # the exact name first
    assert [s.key for s in more_styles.search(listed, "rts")] == ["roots"]  # short name
    assert more_styles.search(listed, "root cell")[0].key == "the-root-cell"  # "The" aside
    assert more_styles.search(listed, "  ") == []


def test_a_journal_style_becomes_its_parent_under_its_name(home):
    xml = asyncio.run(more_styles.download("journal-of-roots", server([])))
    assert "<title>Journal of Roots &amp; Soil</title>" in xml
    assert "citation-number" in xml
    more_styles.keep("journal-of-roots", xml)
    style = styles()["journal-of-roots"]
    assert (style.name, style.kind, style.added) == ("Journal of Roots & Soil", "numeric", True)
    assert style_xml("journal-of-roots") == xml
    assert paper_style("journal-of-roots", "ieee") == "journal-of-roots"
    assert list(styles())[-1] == "journal-of-roots"  # after the bundled ones


def test_names_and_files_are_checked(home):
    with pytest.raises(ValueError):
        more_styles.keep("../evil", PARENT)
    with pytest.raises(ValueError):
        more_styles.keep("fine", "<html>not a style</html>")
    with pytest.raises(ValueError):
        asyncio.run(more_styles.download("../evil", server([])))
    assert style_xml("../evil") == style_xml("apa")


def test_the_paper_carries_an_added_style(home, tmp_path):
    from sciribe.core.fileformat.sciribe_file import read, write
    from sciribe.services.document import DocumentService

    more_styles.keep("parent-numbered", PARENT)
    docs = DocumentService()
    assert docs.set_citation_style("parent-numbered")
    assert docs.document.citation_style_csl == PARENT
    path = tmp_path / "paper.sciribe"
    write(docs.document, path)
    (home / "styles" / "parent-numbered.csl").unlink()  # another computer
    forget()
    opened = DocumentService(read(path).document)
    assert opened.citation_style == "parent-numbered"  # added here too
    assert styles()["parent-numbered"].added
    assert opened.set_citation_style("ieee")
    assert opened.document.citation_style_csl == ""
