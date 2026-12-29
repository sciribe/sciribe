"""Copy the Fluent UI System Icons that Sciribe uses into sciribe/ui/icons/.

The icons come from the npm package @fluentui/svg-icons (MIT, Microsoft). Unpack it
somewhere and point this script at its `icons` folder:

    npm pack @fluentui/svg-icons && tar -xzf fluentui-svg-icons-*.tgz
    uv run python scripts/update_icons.py package/icons

Every icon is the 20 px "regular" (outline) version, drawn in the current text
colour; menus show it at 16 px, the toolbar at 20 px (PLAN.md §2.11). Icons drawn
for Sciribe in the same style (listed in CUSTOM) are kept as they are.
"""

import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "sciribe" / "ui" / "icons"

ICONS = [
    # File
    "document_add",
    "folder_open",
    "dismiss",
    "save",
    "save_edit",
    "folder_search",
    "arrow_import",
    "arrow_export_ltr",
    "settings",
    # Edit
    "arrow_undo",
    "arrow_redo",
    "cut",
    "copy",
    "clipboard_paste",
    "select_all_on",
    "search",
    "text_replace",
    "arrow_down",
    "arrow_up",
    # Insert
    "image",
    "table",
    "data_bar_vertical",
    "math_formula",
    "flowchart",
    "text_quote",
    "number_symbol_square",
    "text_footnote",
    "link",
    "document_page_break",
    "text_arrow_down_right_column",
    # References
    "library",
    "book_add",
    # Review
    "document_edit",
    "chevron_up",
    "chevron_down",
    "document_checkmark",
    "document_dismiss",
    "comment",
    "checkmark",
    # AI
    "bot",
    "history",
    "gauge",
    # Help
    "map",
    "book_open",
    "wrench",
    "cloud",
    "key_command",
    "question_circle",
    "certificate",
    "info",
    "heart",
    # Preview panel
    "panel_right_contract",
    "panel_right",
    "panel_left",
    "panel_left_contract",
    "panel_left_expand",
    "panel_right_expand",
    "arrow_maximize",
    "open",
    "document_pdf",
    # Find bar, messages, status bar
    "chevron_right",
    "lock_closed",
    "warning",
    "error_circle",
    "checkmark_circle",
    "dismiss_circle",
    # Toolbar (PLAN.md §2.2)
    "text_paragraph",
    "text_header_1",
    "text_header_2",
    "text_header_3",
    "text_bold",
    "text_italic",
    "text_underline",
    "text_strikethrough",
    "text_subscript",
    "text_superscript",
    "text_bullet_list_ltr",
    "text_number_list_ltr",
    "text_align_left",
    "text_align_center",
    "text_align_right",
    "text_align_justify",
    "text_color",
    "highlight",
    "more_horizontal",
]

# Filled layers drawn over a regular icon in a colour of their own: the colour bar of
# Text colour and Highlight shows the colour the button applies.
ACCENTS = ["text_color_accent", "highlight_accent"]

# Drawn for Sciribe on the same 20 px grid; not in the Fluent set.
CUSTOM = ["theorem_proof", "citation"]


def main(source: Path) -> None:
    OUT.mkdir(exist_ok=True)
    files = [(n, f"{n}_20_regular.svg") for n in ICONS]
    files += [(n, f"{n}_20_filled.svg") for n in ACCENTS]
    for name, file in files:
        svg = (source / file).read_text("utf-8")
        svg = re.sub(r'\s(width|height)="20"', "", svg)
        svg = svg.replace("<svg ", '<svg fill="currentColor" ', 1)
        (OUT / f"{name}.svg").write_text(svg.strip() + "\n", "utf-8")
    kept = {p.stem for p in OUT.glob("*.svg")}
    missing = [name for name in CUSTOM if name not in kept]
    if missing:
        sys.exit(f"custom icons missing: {', '.join(missing)}")
    print(f"{len(files)} Fluent icons copied to {OUT}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
