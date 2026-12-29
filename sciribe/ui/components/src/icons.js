// The app's icons (PLAN.md §2.11) for the browser-side parts: the same SVG files
// as the Python side (sciribe/ui/icons), bundled by Vite as text.

import arrow_down from "../../icons/arrow_down.svg?raw";
import table_move_above from "../../icons/table_move_above.svg?raw";
import table_move_below from "../../icons/table_move_below.svg?raw";
import table_move_left from "../../icons/table_move_left.svg?raw";
import table_move_right from "../../icons/table_move_right.svg?raw";
import table_delete_row from "../../icons/table_delete_row.svg?raw";
import table_delete_column from "../../icons/table_delete_column.svg?raw";
import table_cells_merge from "../../icons/table_cells_merge.svg?raw";
import table_cells_split from "../../icons/table_cells_split.svg?raw";
import text_align_center from "../../icons/text_align_center.svg?raw";
import text_align_left from "../../icons/text_align_left.svg?raw";
import text_align_right from "../../icons/text_align_right.svg?raw";
import arrow_up from "../../icons/arrow_up.svg?raw";
import checkmark from "../../icons/checkmark.svg?raw";
import chevron_down from "../../icons/chevron_down.svg?raw";
import chevron_right from "../../icons/chevron_right.svg?raw";
import clipboard_paste from "../../icons/clipboard_paste.svg?raw";
import copy from "../../icons/copy.svg?raw";
import cut from "../../icons/cut.svg?raw";
import comment from "../../icons/comment.svg?raw";
import bot from "../../icons/bot.svg?raw";
import dismiss from "../../icons/dismiss.svg?raw";
import keyboard from "../../icons/keyboard.svg?raw";
import table from "../../icons/table.svg?raw";
import flowchart from "../../icons/flowchart.svg?raw";
import book_add from "../../icons/book_add.svg?raw";
import book_open from "../../icons/book_open.svg?raw";
import image from "../../icons/image.svg?raw";
import panel_right_expand from "../../icons/panel_right_expand.svg?raw";

const ICONS = { panel_right_expand, arrow_down, arrow_up, book_add, book_open, bot, flowchart, image, table, checkmark, chevron_down, chevron_right, clipboard_paste, comment, copy, cut, dismiss, keyboard, text_align_left, text_align_center, text_align_right, table_move_above, table_move_below, table_move_left, table_move_right, table_delete_row, table_delete_column, table_cells_merge, table_cells_split };

// An icon as an element, `size` px, in the current text colour.
export function iconElement(name, size = 16) {
  if (!ICONS[name]) throw new Error(`Unknown icon: ${name}`);
  const holder = document.createElement("span");
  holder.className = "sc-icon";
  holder.innerHTML = ICONS[name].trim().replace("<svg ", `<svg width="${size}" height="${size}" aria-hidden="true" focusable="false" `);
  return holder;
}
