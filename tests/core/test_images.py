"""Images (Phase 5 step 1a): files taken, kept in the paper, written as figures."""

import io
import zipfile
from pathlib import Path

import pytest

from sciribe.config.store import SettingsStore
from sciribe.core.document.images import (
    ImageRefused,
    figure_key,
    image_note,
    kind_of,
    new_asset,
    safe_name,
)
from sciribe.core.document.model import Block, Document, Span
from sciribe.core.document.prosemirror import blocks_from_json, document_to_json
from sciribe.core.events import EventBus
from sciribe.core.fileformat.sciribe_file import read, write
from sciribe.core.latex.parser import parse_chunk
from sciribe.core.latex.writer import block_to_latex
from sciribe.services.document import DocumentService
from sciribe.services.settings import SettingsService

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 40


def _pdf(pages: int = 1, password: str = "") -> bytes:
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=100)
    if password:
        writer.encrypt(password)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_png_jpg_and_pdf_are_taken_other_files_refused_with_a_reason() -> None:
    assert kind_of(PNG) == ("png", "image/png")
    assert kind_of(JPG, "photo.jpeg") == ("jpg", "image/jpeg")
    assert kind_of(_pdf(), "fig.pdf") == ("pdf", "application/pdf")
    refused = {
        "SVG isn't supported yet": (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "a.svg"),
        "GIF isn't supported": (b"GIF89a....", "a.png"),
        "TIFF isn't": (b"II*\x00....", "scan"),
        "WebP isn't": (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "a.webp"),
        "HEIC isn't": (b"\x00\x00\x00\x18ftypheic....", "IMG_1.HEIC"),
        "EPS isn't supported: save it as PDF": (b"%!PS-Adobe-3.0 EPSF-3.0", "f.eps"),
        "Only PNG, JPG and PDF": (b"hello", "notes.txt"),
        "can't read": (b"%PDF-1.7 broken", "fig.pdf"),
        "has a password": (_pdf(password="pw"), "fig.pdf"),
    }
    for reason, (data, name) in refused.items():
        with pytest.raises(ImageRefused, match=reason):
            kind_of(data, name)


def test_a_pdf_of_several_pages_says_its_first_is_used() -> None:
    assert (
        image_note(new_asset(_pdf(3), "slides.pdf"))
        == "slides.pdf has 3 pages. Sciribe uses the first."
    )
    assert image_note(new_asset(_pdf(1), "fig.pdf")) == ""
    assert image_note(new_asset(PNG, "a.png")) == ""


def test_names_are_safe_for_latex_and_keys_come_from_the_caption() -> None:
    assert safe_name("Résumé plot (final).PNG", "png") == "Resume-plot-final.png"
    assert safe_name("../../etc", "jpg") == "etc.jpg"
    assert safe_name("", "png") == "image.png"
    assert (
        figure_key("Overview of the trajectory pipeline.", set())
        == "fig:overview-of-the-trajectory"
    )
    assert figure_key("Naïve results", {"fig:naive-results"}) == "fig:naive-results-2"
    assert figure_key("", set()) == "fig:figure"


def _image(asset: str, **kw) -> Block:
    return Block("image", [Span("A "), Span("plot", bold=True)], asset=asset, **kw)


def test_assets_and_images_are_saved_in_the_paper(tmp_path: Path) -> None:
    asset = new_asset(PNG, "plot.png")
    doc = Document(blocks=[_image(asset.ref, width=75, wide=True, key="fig:a-plot")])
    doc.assets[asset.id] = asset
    path = tmp_path / "p.sciribe"
    write(doc, path)
    with zipfile.ZipFile(path) as zf:
        assert zf.read(asset.path) == PNG
        assert zf.getinfo(asset.path).compress_type == zipfile.ZIP_STORED
    back = read(path).document
    block = back.blocks[0]
    assert (block.type, block.asset, block.width, block.wide, block.key) == (
        "image",
        asset.ref,
        75,
        True,
        "fig:a-plot",
    )
    assert back.assets[asset.id].data == PNG and back.assets[asset.id].mime == "image/png"


def test_an_asset_with_a_bad_name_is_left_out(tmp_path: Path) -> None:
    path = tmp_path / "p.sciribe"
    write(Document(blocks=[Block("paragraph", [Span("x")])]), path)
    with zipfile.ZipFile(path, "a") as zf:
        zf.writestr("assets/a1/asset.json", '{"name": "../evil.png"}')
        zf.writestr("assets/a2/asset.json", '{"name": "gone.png"}')
    assert read(path).document.assets == {}


def test_the_word_view_and_latex_show_the_same_figure() -> None:
    block = _image("a1b2/plot.png", width=50, key="fig:x")
    json = document_to_json(Document(blocks=[block]))
    figure = json["content"][0]
    assert figure["type"] == "figure" and figure["attrs"]["asset"] == "a1b2/plot.png"
    back = blocks_from_json(json)[0]
    assert (back.type, back.width, back.key, back.text) == ("image", 50, "fig:x", "A plot")
    latex = block_to_latex(block)
    assert latex == (
        "\\begin{figure}\n\\centering\n\\includegraphics[width=0.5\\columnwidth]{assets/a1b2/plot.png}\n"
        "\\caption{A \\textbf{plot}}\\label{fig:x}\n\\end{figure}"
    )
    parsed = parse_chunk(latex)
    assert (parsed.type, parsed.asset, parsed.width, parsed.key) == (
        "image",
        "a1b2/plot.png",
        50,
        "fig:x",
    )
    wide = block_to_latex(_image("a1b2/plot.png", wide=True))
    assert "\\begin{figure*}" in wide and "width=\\textwidth" in wide and "\\label" not in wide
    assert parse_chunk(wide).wide


def test_a_figure_written_another_way_stays_latex() -> None:
    other = "\\begin{figure}\n\\includegraphics{plot.png}\n\\caption{x}\n\\end{figure}"
    assert parse_chunk(other).type == "latex"


def test_the_preview_compiles_with_the_papers_images(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "config", environ={})
    service = DocumentService(settings=SettingsService(EventBus(), store))
    shown = service.add_image(PNG, "shown.png")
    assert service.add_image(PNG, "again.png") is shown  # the same file kept once
    removed = service.add_image(JPG, "removed.jpg")  # kept for Undo, compiled all the same
    service.document.blocks = [_image(shown.ref)]
    files = service.compile_files()
    assert files == {shown.path: PNG, removed.path: JPG}
    assert "\\usepackage{graphicx}" in service.latex_source()


def test_a_new_size_or_key_is_a_new_block_content() -> None:
    block = _image("a1/p.png")
    for change in ({"width": 75}, {"wide": True}, {"key": "fig:p"}, {"asset": "a2/p.png"}):
        assert (
            Block("image", block.spans, **{"asset": "a1/p.png", **change}).content_hash()
            != block.content_hash()
        )


def test_hand_edits_to_a_figure_are_read_back_when_they_keep_its_form() -> None:
    edited = (
        "\\begin{figure*}\n\\centering\n\\includegraphics[width=0.5\\columnwidth]{assets/a1/p.png}\n"
        "\\caption{Edited \\emph{here}}\n\\label{fig:mine}\n\\end{figure*}"
    )
    block = parse_chunk(edited)
    assert (block.type, block.wide, block.width, block.key, block.text) == (
        "image",
        True,
        50,
        "fig:mine",
        "Edited here",
    )
    assert parse_chunk(edited.replace("figure*}", "figure}")).wide is False
    for other in ("[width=0.6\\columnwidth]", "[scale=0.5]"):
        assert parse_chunk(edited.replace("[width=0.5\\columnwidth]", other)).type == "latex"
    # A placement is kept (step 3b) and written back.
    placed = parse_chunk(edited.replace("\\begin{figure*}", "\\begin{figure*}[!t]"))
    assert (placed.type, placed.placement) == ("image", "!t")
    assert block_to_latex(placed).startswith("\\begin{figure*}[!t]\n")


def test_a_figure_touching_a_paragraph_is_its_own_block() -> None:
    from sciribe.core.latex.parser import split_chunks

    fig = (
        "\\begin{figure}\n\\centering\n\\includegraphics[width=\\columnwidth]{assets/a1/p.png}\n"
        "\\caption{C}\n\\end{figure}"
    )
    chunks = split_chunks(f"Text before.\n{fig}\nText after.")
    assert chunks == ["Text before.", fig, "Text after."]
    assert [parse_chunk(c).type for c in chunks] == ["paragraph", "image", "paragraph"]
    assert split_chunks(f"Only text.\n{fig}") == ["Only text.", fig]
    inline = "Text \\begin{figure}x\\end{figure} more."  # not on its own lines: as written
    assert split_chunks(inline) == [inline]


def test_a_file_keeps_its_figures_key_after_the_figure_is_removed(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "config", environ={})
    service = DocumentService(settings=SettingsService(EventBus(), store))
    asset = service.add_image(PNG, "plot.png")
    shown = Document(blocks=[_image(asset.ref, key="fig:plot")])
    service.update_from_word(document_to_json(shown))
    assert service.document.assets[asset.id].key == "fig:plot"
    service.update_from_word(document_to_json(Document(blocks=[])))
    assert service.document.assets[asset.id].key == "fig:plot"  # kept for the warning
    path = tmp_path / "p.sciribe"
    write(service.document, path)
    assert read(path).document.assets[asset.id].key == "fig:plot"


def test_a_file_deleted_for_good_is_gone_and_counts_as_an_edit() -> None:
    from sciribe.core.fileformat.sciribe_file import content_key

    doc = Document(blocks=[])
    asset = new_asset(PNG, "plot.png")
    doc.assets[asset.id] = asset
    before = content_key(doc)
    doc.assets.pop(asset.id)
    assert content_key(doc) != before


def test_delete_asset(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "config", environ={})
    service = DocumentService(settings=SettingsService(EventBus(), store))
    asset = service.add_image(PNG, "plot.png")
    assert service.delete_asset(asset.id)
    assert asset.id not in service.document.assets
    assert not service.delete_asset(asset.id)
    assert service.compile_files() == {}


def test_an_imported_latex_figure_names_its_asset_as_the_editor_does(tmp_path: Path) -> None:
    from sciribe.core.io.import_latex import read_latex_paper

    (tmp_path / "plot.png").write_bytes(PNG)
    (tmp_path / "main.tex").write_text(
        "\\documentclass{article}\n\\usepackage{graphicx}\n\\begin{document}\nText.\n"
        "\\begin{figure}\n\\centering\n\\includegraphics[width=\\columnwidth]{plot.png}\n"
        "\\caption{A plot}\\label{fig:plot}\n\\end{figure}\n\\end{document}\n"
    )
    document = read_latex_paper(tmp_path / "main.tex", Document())[0].document
    figure = next(b for b in document.blocks if b.type == "image")
    asset = next(iter(document.assets.values()))
    assert figure.asset == asset.ref  # <id>/<name>, not assets/<id>/<name>
    assert f"{{assets/{asset.ref}}}" in block_to_latex(figure)
