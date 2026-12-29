"""Books by ISBN (step 7c), against a fake network."""

import asyncio

import httpx

from sciribe.core.citations import books, literature, verify

PUTNAM = {
    "title": "Bowling alone",
    "subtitle": "the collapse and revival of American community",
    "authors": [{"name": "Robert D. Putnam"}],
    "publishers": [{"name": "Simon & Schuster"}],
    "publish_places": [{"name": "New York"}],
    "publish_date": "2000",
    "number_of_pages": 541,
}


def test_isbns_written_any_way():
    assert books.isbn13("0-684-83283-6") == "9780684832838"  # ISBN-10 to 13
    assert books.isbn13("978-0-684-83283-8") == "9780684832838"
    assert books.isbn13("978-0-684-83283-9") == ""  # the check digit disagrees
    assert books.find_isbns("Putnam (2000). ISBN 978 0 684 83283 8. Also 0684832836.") == [
        "9780684832838"
    ]
    assert books.find_isbns("10.1007/978-3-030-58548-8 and 12345") == []


def test_crossref_first_then_open_library():
    asked = []

    def handler(request):
        asked.append(request.url.host)
        if request.url.host == "api.crossref.org":
            assert "isbn:9780684832838,type:book" in request.url.params["filter"]
            return httpx.Response(200, json={"message": {"items": []}})
        return httpx.Response(200, json={"ISBN:9780684832838": PUTNAM})

    found = asyncio.run(books.by_isbn(["9780684832838"], True, httpx.MockTransport(handler)))
    assert asked == ["api.crossref.org", "openlibrary.org"]
    item = found.items[0]
    assert item["title"] == "Bowling alone: the collapse and revival of American community"
    assert item["author"] == [{"family": "Putnam", "given": "Robert D."}]
    assert item["publisher"] == "Simon & Schuster" and item["issued"] == {"date-parts": [[2000]]}
    assert item["type"] == "book" and item["ISBN"] == "9780684832838"


def test_open_library_off_and_nothing_found():
    asked = []

    def handler(request):
        asked.append(request.url.host)
        return httpx.Response(200, json={"message": {"items": []}})

    found = asyncio.run(books.by_isbn(["9780684832838"], False, httpx.MockTransport(handler)))
    assert asked == ["api.crossref.org"] and not found.items
    assert found.problem.endswith("Open Library (off) has more books.")


def test_find_sends_an_isbn_to_the_books():
    def handler(request):
        if request.url.host == "api.crossref.org":
            return httpx.Response(200, json={"message": {"items": []}})
        return httpx.Response(200, json={"ISBN:9780684832838": PUTNAM})

    found = asyncio.run(
        literature.find("ISBN 0-684-83283-6", {"openlibrary"}, httpx.MockTransport(handler))
    )
    assert found.items[0]["ISBN"] == "9780684832838"


def test_a_book_verified_by_its_isbn():
    book = {"type": "book", "title": "Bowling Alone", "ISBN": "0-684-83283-6"}
    assert verify.ident(book) == "isbn:9780684832838"
    assert verify.ident(dict(book, type="article-journal")) == ""
    assert verify.ident(dict(book, DOI="10.1/x")) == "doi:10.1/x"

    def handler(request):
        if request.url.host == "api.crossref.org":
            return httpx.Response(200, json={"message": {"items": []}})
        return httpx.Response(200, json={"ISBN:9780684832838": PUTNAM})

    record = asyncio.run(verify.fetch("isbn:9780684832838", httpx.MockTransport(handler)))
    assert record.source == "Open Library"
    item = dict(book, author=[{"family": "Putnam"}])
    assert verify.mark(item, record).state == "verified"  # a subtitle left out
    nowhere = verify.Record("isbn:9780684832838", "Open Library", False)
    assert verify.mark(item, nowhere) is None  # unknown, not made up


def test_a_mistyped_isbn_is_said():
    found = asyncio.run(literature.find("978-0-262-03561-4", set()))
    assert "isn't valid" in found.problem and not found.items
    assert books.looks_like_isbn("ISBN 12") and not books.looks_like_isbn("Deep roots")
