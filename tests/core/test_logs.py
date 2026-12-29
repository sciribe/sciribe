import logging

from sciribe.core.logs import FORMAT, RedactingFormatter, redact


def test_secrets_are_taken_out_of_urls():
    url = "https://api.openalex.org/works?search=weak+ties&per_page=10&api_key=abc123XYZ"
    assert redact(url) == "https://api.openalex.org/works?search=weak+ties&per_page=10&api_key=…"
    assert redact("GET /x?key=AIza-secret&alt=json") == "GET /x?key=…&alt=json"
    assert redact('token=t0k "next"') == 'token=… "next"'
    # Words that only look alike stay.
    assert redact("bibkeys=ISBN:123 monkey=1") == "bibkeys=ISBN:123 monkey=1"


def test_the_formatter_redacts_messages_arguments_and_tracebacks():
    formatter = RedactingFormatter(FORMAT)
    record = logging.LogRecord(
        "httpx", logging.INFO, __file__, 1, "HTTP Request: %s %s", ("GET", "u?api_key=s3"), None
    )
    assert formatter.format(record).endswith(" INFO httpx: HTTP Request: GET u?api_key=…")
    try:
        raise ValueError("Client error for url https://x.org/w?api_key=s3cret")
    except ValueError:
        import sys

        record = logging.LogRecord("x", logging.ERROR, __file__, 1, "failed", (), sys.exc_info())
    out = formatter.format(record)
    assert "s3cret" not in out and "api_key=…" in out
