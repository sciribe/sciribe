"""Images kept in the paper (PLAN.md §4, Phase 5 step 1): which files are taken, the
name a file is kept under, and the key a figure gets from its caption."""

from __future__ import annotations

import io
import logging
import re
import unicodedata

from sciribe.core.text import tx

from .model import Asset, new_id

MAX_BYTES = 50 * 1024 * 1024  # a larger image is refused
# The formats the LaTeX compiler takes directly, by their first bytes.
_KINDS = (
    (b"\x89PNG\r\n\x1a\n", "png", "image/png"),
    (b"\xff\xd8\xff", "jpg", "image/jpeg"),
    (b"%PDF-", "pdf", "application/pdf"),
)
# Formats LaTeX can't include, known by their first bytes, then by their extension.
_OTHER_MAGIC = (
    (b"GIF8", "gif"),
    (b"BM", "bmp"),
    (b"II*\x00", "tiff"),
    (b"MM\x00*", "tiff"),
    (b"%!PS", "eps"),
    (b"\xc5\xd0\xd3\xc6", "eps"),  # EPS with a preview
)
_RASTER = "save it as PNG or JPG, then insert it."
_REASONS = {
    "svg": "SVG isn't supported yet: save it as PDF or PNG, then insert it.",
    "eps": "EPS isn't supported: save it as PDF, then insert it.",
    "ps": "PostScript isn't supported: save it as PDF, then insert it.",
    "gif": f"GIF isn't supported: {_RASTER}",
    "bmp": f"BMP isn't supported: {_RASTER}",
    "tiff": f"TIFF isn't supported: {_RASTER}",
    "tif": f"TIFF isn't supported: {_RASTER}",
    "webp": f"WebP isn't supported: {_RASTER}",
    "heic": f"HEIC isn't supported: {_RASTER}",
    "heif": f"HEIC isn't supported: {_RASTER}",
}
logging.getLogger("pypdf").setLevel(logging.ERROR)


class ImageRefused(Exception):
    """Why a file can't be inserted, worded for the user."""


def kind_of(data: bytes, name: str = "") -> tuple[str, str]:
    """The file's extension and media type, from its first bytes; ImageRefused with
    the reason when Sciribe can't use it."""
    if len(data) > MAX_BYTES:
        raise ImageRefused(
            tx("images.the_image_is_larger_than", max_bytes=MAX_BYTES // (1024 * 1024))
        )
    for magic, ext, mime in _KINDS:
        if data.startswith(magic):
            if ext == "pdf":
                pdf_pages(data)  # refused when it can't be read
            return ext, mime
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    for magic, kind in _OTHER_MAGIC:
        if data.startswith(magic):
            ext = kind
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"mif1", b"msf1"):
        ext = "heic"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext = "webp"
    elif data.lstrip()[:5] in (b"<?xml", b"<svg ") or ext == "svg":
        ext = "svg"
    raise ImageRefused(_REASONS.get(ext, "Only PNG, JPG and PDF images can be inserted."))


def pdf_pages(data: bytes) -> int:
    """How many pages a PDF figure has (its first is used); ImageRefused when it is
    damaged, locked with a password or empty."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ImageRefused(tx("images.the_pdf_is_locked_with"))
        pages = len(reader.pages)
    except ImageRefused:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError) as exc:
        raise ImageRefused(tx("images.the_pdf_can_t_be")) from exc
    if not pages:
        raise ImageRefused(tx("images.the_pdf_has_no_pages"))
    return pages


def image_note(asset: Asset) -> str:
    """What to tell the user about an inserted file: a PDF of several pages shows its
    first only."""
    if asset.mime != "application/pdf":
        return ""
    pages = pdf_pages(asset.data)
    return tx("images.has_pages_the_first_is", name=asset.name, pages=pages) if pages > 1 else ""


def safe_name(name: str, ext: str) -> str:
    """A file name LaTeX reads without trouble: ASCII letters, digits, - and _, the
    right extension."""
    name = name.replace("\\", "/").rsplit("/", 1)[-1]  # the file's own name, no folders
    stem = name.rsplit(".", 1)[0] if "." in name else name
    stem = unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode()
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-_")[:40] or "image"
    return f"{stem}.{ext}"


def new_asset(data: bytes, name: str) -> Asset:
    """The file as an asset; ImageRefused when it can't be used."""
    ext, mime = kind_of(data, name)
    return Asset(id=new_id("a"), name=safe_name(name, ext), data=data, mime=mime)


def figure_key(caption: str, taken: set[str]) -> str:
    """fig: and the caption's first words (at most four), not one already taken."""
    plain = unicodedata.normalize("NFKD", caption.lower()).encode("ascii", "ignore").decode()
    words = re.findall(r"[a-z0-9]+", plain)
    stem = "fig:" + ("-".join(words[:4]) or "figure")
    key, n = stem, 2
    while key in taken:
        key, n = f"{stem}-{n}", n + 1
    return key
