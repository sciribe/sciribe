// Tables in the Word view (PLAN.md §12, Phase 5 step 3a): a table block is its caption,
// typed above, and a table of one-paragraph cells, the first row the header. Its lines
// (grid, booktabs, rules) are the template's; a bar over it adds and removes rows and
// columns, aligns the column, edits the key and, on two columns, the span.

import { Node, mergeAttributes } from "@tiptap/core";
import { DOMParser as PMDOMParser, Fragment } from "@tiptap/pm/model";
import { Table, TableCell, TableHeader, TableRow } from "@tiptap/extension-table";
import { NodeSelection, Plugin, PluginKey, TextSelection } from "@tiptap/pm/state";
import { CellSelection, TableMap, mergeCells, selectedRect } from "@tiptap/pm/tables";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import { showToast } from "./fields.js";
import { figureKey, selectOnFocus } from "./figure.js";
import { iconElement } from "./icons.js";
import { NO_TRACK, trackInserted } from "./track_edits.js";
import { renameFigureKey } from "./xref.js";

import { tx } from "./text.js";
const FIELDS = ["title", "authors", "abstract", "keywords"];
const ALIGNS = [
  ["left", "text_align_left", tx("editor.tables.align_the_column_left")],
  ["center", "text_align_center", tx("editor.tables.centre_the_column")],
  ["right", "text_align_right", tx("editor.tables.align_the_column_right")],
];

// The cell's alignment, the same for its whole column (the LaTeX column's l, c, r).
const alignAttr = {
  align: {
    default: "left",
    parseHTML: (el) => el.getAttribute("data-align") || "left",
    renderHTML: (a) => ({ "data-align": a.align }),
  },
};
const CELL = "paragraph"; // one paragraph per cell: a LaTeX cell is one line

export const SciTable = Table.extend({ group: "sciTable", allowGapCursor: false }).configure({
  resizable: false,
  View: null,
  cellMinWidth: 40,
});
export const SciRow = TableRow;
export const SciCell = TableCell.extend({ content: CELL, addAttributes() { return { ...this.parent?.(), ...alignAttr }; } });
export const SciHeader = TableHeader.extend({ content: CELL, addAttributes() { return { ...this.parent?.(), ...alignAttr }; } });

export const TableCaption = Node.create({
  name: "tableCaption",
  content: "inline*",
  defining: true,
  parseHTML: () => [{ tag: "div.sc-table-caption" }],
  renderHTML: ({ HTMLAttributes }) => ["div", mergeAttributes(HTMLAttributes, { class: "sc-table-caption" }), 0],
});

// The table block around the cursor or at a position: { node, pos }.
export function tableAt($pos) {
  for (let d = $pos.depth; d > 0; d--) {
    if ($pos.node(d).type.name === "tableFigure") return { node: $pos.node(d), pos: $pos.before(d) };
  }
  return null;
}

// The cell holding the cursor, its table's position and its column: for the bar.
function cellAt(state) {
  const $pos = state.selection instanceof CellSelection ? state.selection.$headCell : state.selection.$from;
  for (let d = $pos.depth; d > 0; d--) {
    const name = $pos.node(d).type.name;
    if (name === "tableCell" || name === "tableHeader") {
      const tableStart = $pos.start(d - 2);
      const map = TableMap.get($pos.node(d - 2));
      const rect = map.findCell($pos.before(d) - tableStart);
      return { table: $pos.node(d - 2), tableStart, map, column: rect.left, row: rect.top, cell: $pos.node(d) };
    }
  }
  return null;
}

function button(text, title, onClick, className = "") {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = text;
  b.title = title;
  if (className) b.className = className;
  b.addEventListener("mousedown", (e) => {
    e.preventDefault(); // the cursor stays in its cell
    e.stopPropagation();
  });
  b.addEventListener("click", (e) => {
    e.preventDefault();
    onClick();
  });
  return b;
}

// An icon button of the bar, its title its label.
function iconButton(icon, title, onClick, className = "") {
  const b = button("", title, onClick, `sc-table-icon ${className}`.trim());
  b.append(iconElement(icon, 15));
  b.setAttribute("aria-label", title);
  return b;
}

// A table edit that is structure, not text: never a tracked change.
const structural = (editor, run) => {
  const chain = editor.chain().focus().command(({ tr }) => {
    tr.setMeta(NO_TRACK, true);
    return true;
  });
  return run(chain).run();
};

// Merge the selected cells (step 3c): one cell spanning their rectangle, holding
// their text joined (a cell is one line); as prosemirror-tables' mergeCells, which
// would give the cell several paragraphs.
function mergeSelected(editor) {
  const { state } = editor;
  const sel = state.selection;
  if (!(sel instanceof CellSelection) || sel.$anchorCell.pos === sel.$headCell.pos) {
    showToast(tx("editor.tables.select_the_cells_to_merge"));
    return;
  }
  if (!mergeCells(state)) {
    showToast(tx("editor.tables.these_cells_can_t_be"));
    return;
  }
  const rect = selectedRect(state);
  const { map, table, tableStart } = rect;
  const { schema } = state;
  const tr = state.tr;
  const seen = new Set();
  const parts = [];
  let first = null;
  for (let row = rect.top; row < rect.bottom; row++) {
    for (let col = rect.left; col < rect.right; col++) {
      const offset = map.map[row * map.width + col];
      if (seen.has(offset)) continue;
      seen.add(offset);
      const cell = table.nodeAt(offset);
      const para = cell.firstChild;
      if (para?.content.size) {
        if (parts.length) parts.push(schema.text(" "));
        para.content.forEach((n) => parts.push(n));
      }
      if (first === null) first = { offset, cell };
      else {
        const at = tr.mapping.map(tableStart + offset);
        tr.delete(at, at + cell.nodeSize);
      }
    }
  }
  const at = tr.mapping.map(tableStart + first.offset);
  const merged = first.cell.type.create(
    { ...first.cell.attrs, colspan: rect.right - rect.left, rowspan: rect.bottom - rect.top, colwidth: null },
    schema.nodes.paragraph.create(null, parts),
  );
  tr.replaceWith(at, at + first.cell.nodeSize, merged);
  tr.setSelection(TextSelection.create(tr.doc, at + 2 + merged.firstChild.content.size));
  editor.view.dispatch(tr.setMeta(NO_TRACK, true).scrollIntoView());
  editor.view.focus();
}

function splitSelected(editor) {
  const at = cellAt(editor.state);
  const cell = at && at.table.nodeAt(at.map.map[at.row * at.map.width + at.column]);
  if (!cell || (cell.attrs.colspan || 1) * (cell.attrs.rowspan || 1) === 1) {
    showToast(tx("editor.tables.only_a_merged_cell_can"));
    return;
  }
  structural(editor, (chain) => chain.splitCell());
}

function alignColumn(editor, align) {
  const at = cellAt(editor.state);
  if (!at) return;
  const tr = editor.state.tr;
  for (let row = 0; row < at.map.height; row++) {
    const offset = at.map.map[row * at.map.width + at.column];
    const pos = at.tableStart + offset;
    const cell = tr.doc.nodeAt(pos);
    if (cell && cell.attrs.align !== align) tr.setNodeMarkup(pos, undefined, { ...cell.attrs, align });
  }
  editor.view.dispatch(tr.setMeta(NO_TRACK, true));
  editor.view.focus();
}

export const TableFigure = Node.create({
  name: "tableFigure",
  group: "block",
  content: "tableCaption sciTable",
  defining: true,
  isolating: true,
  selectable: true,
  draggable: false,
  addAttributes: () => ({
    key: { default: "", parseHTML: (el) => el.getAttribute("data-key") || "", renderHTML: (a) => (a.key ? { "data-key": a.key } : {}) },
    wide: { default: false, parseHTML: (el) => el.hasAttribute("data-wide"), renderHTML: (a) => (a.wide ? { "data-wide": "" } : {}) },
    lines: { default: "booktabs", parseHTML: (el) => el.getAttribute("data-lines") || "booktabs", renderHTML: (a) => ({ "data-lines": a.lines }) },
    placement: { default: "", parseHTML: (el) => el.getAttribute("data-placement") || "", renderHTML: (a) => (a.placement ? { "data-placement": a.placement } : {}) },
    // Pending as a whole with Track changes on (step 3d): { kind, id, author }; a copy
    // pasted elsewhere is new, so it isn't copied.
    change: { default: null, rendered: false, keepOnSplit: false },
  }),
  parseHTML: () => [{ tag: "div.sc-table[data-lines]" }],
  renderHTML: ({ HTMLAttributes }) => ["div", mergeAttributes(HTMLAttributes, { class: "sc-table" }), 0],
  addKeyboardShortcuts() {
    // Every cell selected and Backspace: the whole table block goes (the table alone
    // can't, its caption needs it).
    const removeWhole = ({ editor }) => {
      const sel = editor.state.selection;
      if (!(sel instanceof CellSelection)) return false;
      const found = tableAt(sel.$anchorCell);
      const map = TableMap.get(found.node.child(1));
      let count = 0;
      sel.forEachCell(() => count++);
      if (count < map.width * map.height) return false;
      editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, found.pos)).deleteSelection());
      return true;
    };
    // Backspace at the start of the caption selects the table (as for a figure); a
    // second Backspace removes it.
    const selectFromCaption = ({ editor }) => {
      const { $from, empty } = editor.state.selection;
      if (!empty || $from.parent.type.name !== "tableCaption" || $from.parentOffset > 0) return false;
      const found = tableAt($from);
      if (!found) return false;
      editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, found.pos)));
      return true;
    };
    return {
      Backspace: (props) => removeWhole(props) || selectFromCaption(props),
      Delete: removeWhole,
      "Mod-Backspace": removeWhole,
      "Mod-Delete": removeWhole,
      // Enter in the caption: to the first cell. In a cell: the next row's cell.
      Enter: ({ editor }) => {
        const { $from } = editor.state.selection;
        if ($from.parent.type.name === "tableCaption") {
          const found = tableAt($from);
          return editor.commands.setTextSelection(found.pos + 1 + found.node.child(0).nodeSize + 4);
        }
        return !!cellAt(editor.state); // a cell is one line: Enter does nothing there
      },
      // No line breaks in a caption or a cell: each is one line in LaTeX.
      "Shift-Enter": ({ editor }) => !!tableAt(editor.state.selection.$from),
    };
  },
  addNodeView:
    () =>
    ({ node, editor, getPos }) => {
      const dom = document.createElement("div");
      dom.className = "sc-table";
      const set = (attrs) => {
        const pos = getPos();
        if (typeof pos !== "number") return;
        const now = editor.state.doc.nodeAt(pos);
        editor.view.dispatch(editor.state.tr.setNodeMarkup(pos, undefined, { ...now.attrs, ...attrs }).setMeta(NO_TRACK, true));
      };
      const bar = document.createElement("div");
      bar.className = "sc-table-tools";
      bar.contentEditable = "false";
      const group = (...items) => {
        const g = document.createElement("span");
        g.className = "sc-table-group";
        g.append(...items);
        return g;
      };
      const aligns = ALIGNS.map(([align, icon, title]) => {
        const b = iconButton(icon, title, () => alignColumn(editor, align), "sc-table-align");
        b.dataset.align = align;
        return b;
      });
      // The key cross-references use (as the figure's, step 2b).
      const keyBox = document.createElement("input");
      keyBox.className = "sc-fig-key";
      keyBox.spellcheck = false;
      keyBox.placeholder = "key";
      keyBox.title = tx("editor.tables.key_for_cross_references_renaming");
      keyBox.setAttribute("aria-label", tx("editor.tables.table_key"));
      keyBox.addEventListener("mousedown", (e) => e.stopPropagation());
      const fit = () => (keyBox.style.width = `${Math.max(6, Math.min(28, keyBox.value.length + 1))}ch`);
      const commit = () => {
        const pos = getPos();
        if (typeof pos !== "number") return;
        const why = renameFigureKey(editor, pos, keyBox.value);
        if (why) {
          showToast(why);
          keyBox.value = current.attrs.key || "";
          fit();
        }
      };
      selectOnFocus(keyBox);
      keyBox.addEventListener("input", fit);
      keyBox.addEventListener("keydown", (e) => {
        e.stopPropagation();
        if (e.key === "Enter" || e.key === "Escape") {
          e.preventDefault();
          if (e.key === "Enter") commit();
          else keyBox.value = current.attrs.key || "";
          fit();
          editor.commands.focus();
        }
      });
      keyBox.addEventListener("blur", () => {
        if (keyBox.value.trim() !== (current.attrs.key || "")) commit();
      });
      const span = button("", "", () => set({ wide: !current.attrs.wide }), "sc-fig-span sc-table-span");
      bar.append(
        group(
          iconButton("table_move_above", tx("editor.tables.add_a_row_above"), () => structural(editor, (c) => c.addRowBefore())),
          iconButton("table_move_below", tx("editor.tables.add_a_row_below"), () => structural(editor, (c) => c.addRowAfter())),
          iconButton("table_move_left", tx("editor.tables.add_a_column_to_the"), () => structural(editor, (c) => c.addColumnBefore())),
          iconButton("table_move_right", tx("editor.tables.add_a_column_to_the_2"), () => structural(editor, (c) => c.addColumnAfter())),
          iconButton("table_delete_row", tx("editor.tables.remove_this_row"), () => structural(editor, (c) => c.deleteRow())),
          iconButton("table_delete_column", tx("editor.tables.remove_this_column"), () => structural(editor, (c) => c.deleteColumn())),
        ),
        group(
          iconButton("table_cells_merge", tx("editor.tables.merge_the_selected_cells_drag"), () => mergeSelected(editor), "sc-table-merge"),
          iconButton("table_cells_split", tx("editor.tables.split_the_merged_cell"), () => splitSelected(editor), "sc-table-split"),
        ),
        group(...aligns),
        keyBox,
        span,
      );
      const content = document.createElement("div");
      content.className = "sc-table-content";
      dom.append(bar, content);
      // A click on the table's frame (around the cells, or the bar's empty part)
      // selects it whole, as a click selects an equation: Delete or Backspace removes it.
      const frame = (target) => target === dom || target === content || target === bar || (target.classList?.contains("sc-table-group") && bar.contains(target));
      dom.addEventListener("mousedown", (event) => {
        if (event.button !== 0 || !frame(event.target)) return;
        event.preventDefault();
        const pos = getPos();
        if (typeof pos !== "number") return;
        editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, pos)));
        editor.view.focus();
      });
      let current = node;
      const draw = (n) => {
        current = n;
        dom.dataset.lines = n.attrs.lines;
        dom.toggleAttribute("data-wide", !!n.attrs.wide);
        span.textContent = n.attrs.wide ? tx("editor.tables.spans_both_columns") : tx("editor.tables.single_column");
        span.title = n.attrs.wide ? tx("editor.tables.click_to_keep_it_in") : tx("editor.tables.click_to_span_both_columns");
        dom.classList.toggle("sc-table-nocaption", n.child(0).content.size === 0);
        if (document.activeElement !== keyBox) {
          keyBox.value = n.attrs.key || "";
          fit();
        }
      };
      draw(node);
      return {
        dom,
        contentDOM: content,
        update(next) {
          if (next.type.name !== "tableFigure") return false;
          draw(next);
          return true;
        },
        selectNode: () => dom.classList.add("ProseMirror-selectednode"),
        deselectNode: () => dom.classList.remove("ProseMirror-selectednode"),
        stopEvent: (event) => bar.contains(event.target) || (event.type.startsWith("mouse") && frame(event.target)),
        ignoreMutation: (m) => bar.contains(m.target) || (m.type === "attributes" && m.target === dom),
      };
    },
  addProseMirrorPlugins() {
    return [
      // The header is the first row and the rows its cells span (step 3c): its cells
      // are header cells, the others not, whatever merging, splitting or adding rows
      // did; and new cells take their column's alignment.
      new Plugin({
        key: new PluginKey("sciribeTableHeaders"),
        appendTransaction(transactions, _old, state) {
          if (!transactions.some((t) => t.docChanged)) return null;
          const tr = state.tr;
          state.doc.descendants((node, pos) => {
            if (node.type.name === "table") {
              fixHeaders(state.schema, node, pos + 1, tr);
              return false;
            }
            return node.type.name === "doc" || node.type.name === "tableFigure";
          });
          return tr.steps.length ? tr.setMeta("addToHistory", false).setMeta(NO_TRACK, true) : null;
        },
      }),
      new Plugin({
        key: new PluginKey("sciribeTables"),
        props: {
          // A table copied from Word, Excel or a web page, or tab-separated text, is
          // a table (step 3b); in a table's cells, prosemirror-tables pastes cells.
          handlePaste: (view, event) => {
            if (cellAt(view.state)) return false;
            const found = clipboardTables(event.clipboardData);
            if (!found) return false;
            event.preventDefault();
            pasteTables(this.editor, found);
            return true;
          },
          // The table holding the cursor shows its bar, its column's alignment pressed.
          decorations(state) {
            const found = tableAt(state.selection.$from);
            if (!found) return null;
            const at = cellAt(state);
            const align = at ? at.table.nodeAt(at.map.map[at.column])?.attrs.align || "left" : "";
            const attrs = { class: "sc-table-active", "data-column-align": align };
            const sel = state.selection;
            if (sel instanceof CellSelection && sel.$anchorCell.pos !== sel.$headCell.pos) attrs["data-can-merge"] = "";
            if (at && (at.cell.attrs.colspan || 1) * (at.cell.attrs.rowspan || 1) > 1) attrs["data-can-split"] = "";
            return DecorationSet.create(state.doc, [Decoration.node(found.pos, found.pos + found.node.nodeSize, attrs)]);
          },
        },
        // The key from the caption, when the cursor first leaves a captioned table.
        appendTransaction(transactions, oldState, state) {
          if (!transactions.some((t) => t.selectionSet || t.docChanged)) return null;
          const was = oldState.selection.node;
          const left = tableAt(oldState.selection.$from) || (was?.type.name === "tableFigure" ? { node: was } : null);
          if (!left) return null;
          const now = tableAt(state.selection.$from);
          if (now && now.node.attrs.id === left.node.attrs.id) return null;
          // The table itself selected (its frame clicked): not left yet.
          if (state.selection.node?.attrs.id === left.node.attrs.id) return null;
          let target = null;
          const taken = new Set();
          state.doc.descendants((n, pos) => {
            if (n.attrs?.key) taken.add(n.attrs.key);
            if (n.type.name === "tableFigure" && n.attrs.id === left.node.attrs.id) target = { n, pos };
            return n.type.name !== "tableFigure";
          });
          const caption = target?.n.child(0).textContent.trim();
          if (!target || target.n.attrs.key || !caption) return null;
          const key = figureKey(caption, taken, "tab");
          return state.tr
            .setNodeMarkup(target.pos, undefined, { ...target.n.attrs, key })
            .setMeta("addToHistory", false)
            .setMeta(NO_TRACK, true);
        },
      }),
    ];
  },
});

function fixHeaders(schema, table, start, tr) {
  const map = TableMap.get(table);
  let header = 1;
  for (let grown = true; grown; ) {
    grown = false;
    for (let r = 0; r < header && r < map.height; r++) {
      for (let c = 0; c < map.width; c++) {
        const offset = map.map[r * map.width + c];
        const cell = table.nodeAt(offset);
        const top = map.findCell(offset).top;
        const end = top + (cell.attrs.rowspan || 1);
        if (end > header) {
          header = end;
          grown = true;
        }
      }
    }
  }
  // A column's alignment: new cells (added rows, Tab at the end) come left-aligned,
  // so a column holding another alignment keeps it for all its one-column cells.
  const aligns = [];
  for (let c = 0; c < map.width; c++) {
    const counts = {};
    for (let r = 0; r < map.height; r++) {
      const offset = map.map[r * map.width + c];
      const cell = table.nodeAt(offset);
      if ((cell.attrs.colspan || 1) === 1 && cell.attrs.align !== "left") counts[cell.attrs.align] = (counts[cell.attrs.align] || 0) + 1;
    }
    aligns.push(Object.keys(counts).sort((a, b) => counts[b] - counts[a])[0] || "left");
  }
  const seen = new Set();
  for (let i = 0; i < map.map.length; i++) {
    const offset = map.map[i];
    if (seen.has(offset)) continue;
    seen.add(offset);
    const cell = table.nodeAt(offset);
    const rect = map.findCell(offset);
    const want = rect.top < header ? "tableHeader" : "tableCell";
    const align = (cell.attrs.colspan || 1) === 1 ? aligns[rect.left] : cell.attrs.align;
    if (cell.type.name !== want || cell.attrs.align !== align) tr.setNodeMarkup(start + offset, schema.nodes[want], { ...cell.attrs, align });
  }
}

// Where a table goes: between top-level blocks, after the opening fields, before the
// References section (as a figure).
function blockPlace(doc, pos) {
  const $pos = doc.resolve(Math.max(0, Math.min(pos, doc.content.size)));
  const at = $pos.depth >= 1 ? ($pos.parentOffset === 0 && $pos.depth === 1 ? $pos.before(1) : $pos.after(1)) : pos;
  let first = 0;
  let refs = doc.content.size;
  doc.forEach((node, offset) => {
    if (FIELDS.includes(node.type.name)) first = offset + node.nodeSize;
    if (node.type.name === "references") refs = Math.min(refs, offset);
  });
  return Math.min(Math.max(at, first), refs);
}

// The template's lines for new tables (set with the style).
let templateLines = "booktabs";
// Where the template puts a table's caption (step 7a-2b-2): above, or below.
let captionBelow = false;
const ALIGN_NAMES = { l: "left", c: "center", r: "right" };

// A table as plain data (step 3c): { n columns, cells row by row, each { text,
// across, down } or null where a merged cell covers it, aligns (l, c, r), caption }.
function gridFromRows(rows, aligns = null, caption = "") {
  const n = Math.max(1, ...rows.map((r) => r.length));
  const cells = rows.flatMap((row) => Array.from({ length: n }, (_, c) => ({ text: (row[c] || "").trim(), across: 1, down: 1 })));
  return { n, cells, aligns: aligns || Array(n).fill("l"), caption };
}

// The header: the first row and the rows its cells span down to.
function headerRows(grid) {
  let header = 1;
  for (let grown = true; grown; ) {
    grown = false;
    for (let i = 0; i < header * grid.n && i < grid.cells.length; i++) {
      const cell = grid.cells[i];
      if (cell && Math.floor(i / grid.n) + cell.down > header) {
        header = Math.floor(i / grid.n) + cell.down;
        grown = true;
      }
    }
  }
  return header;
}

// A table block from plain data.
function tableNode(schema, grid, lines) {
  const header = headerRows(grid);
  const height = grid.cells.length / grid.n;
  const tableRows = [];
  for (let r = 0; r < height; r++) {
    const cells = [];
    for (let c = 0; c < grid.n; c++) {
      const cell = grid.cells[r * grid.n + c];
      if (!cell) continue;
      const para = schema.nodes.paragraph.create(null, cell.text ? schema.text(cell.text) : null);
      const attrs = { align: ALIGN_NAMES[grid.aligns[c]] || "left", colspan: cell.across, rowspan: cell.down };
      cells.push(schema.nodes[r < header ? "tableHeader" : "tableCell"].create(attrs, para));
    }
    tableRows.push(schema.nodes.tableRow.create(null, cells));
  }
  const caption = grid.caption?.trim() ? schema.text(grid.caption.trim()) : null;
  return schema.nodes.tableFigure.create({ lines }, [schema.nodes.tableCaption.create(null, caption), schema.nodes.table.create(null, tableRows)]);
}

// Blocks put at the cursor: in place of an empty paragraph, else after the cursor's
// block; the cursor in the first table's caption. With Track changes on, a pending
// insertion (step 3d).
function insertBlocks(editor, nodes) {
  if (!nodes.length) return;
  const { state } = editor;
  const { $from, empty } = state.selection;
  const top = $from.depth >= 1 ? $from.node(1) : null;
  const tr = state.tr;
  let at;
  if (empty && top?.type.name === "paragraph" && !top.content.size) {
    at = $from.before(1);
    tr.replaceWith(at, at + top.nodeSize, nodes);
  } else {
    at = blockPlace(state.doc, $from.pos);
    tr.insert(at, nodes);
  }
  let first = at;
  for (const n of nodes) {
    if (n.type.name === "tableFigure") break;
    first += n.nodeSize;
  }
  tr.setSelection(TextSelection.create(tr.doc, first + 2)).setMeta(NO_TRACK, true).scrollIntoView();
  editor.view.dispatch(trackInserted(editor, tr));
  editor.view.focus();
}

/** A table of `rows` × `cols` at the cursor, drawn with the template's lines. */
export function insertTable(editor, rows, cols, lines = templateLines) {
  const grid = gridFromRows(Array.from({ length: rows }, () => Array(cols).fill("")));
  insertBlocks(editor, [tableNode(editor.schema, grid, lines)]);
}

// Step 3b: tables on the clipboard. ---------------------------------------------

const cellText = (el) => (el.textContent || "").replace(/\s+/g, " ").trim();
const alignOf = (el) => {
  const a = (el.getAttribute("align") || el.style?.textAlign || "").toLowerCase();
  return a === "center" ? "c" : a === "right" ? "r" : "l";
};

// An HTML table as plain data, its merged cells (colspan, rowspan) kept (step 3c).
function readHtmlTable(table) {
  const placed = new Map(); // "r,c" -> { text, across, down, align }
  const taken = new Set();
  let n = 0;
  let height = 0;
  [...table.rows].forEach((tr, r) => {
    let c = 0;
    for (const el of tr.cells) {
      while (taken.has(`${r},${c}`)) c++;
      const across = Math.max(1, Math.min(el.colSpan || 1, 50));
      const down = Math.max(1, Math.min(el.rowSpan || 1, 200));
      placed.set(`${r},${c}`, { text: cellText(el), across, down, align: alignOf(el) });
      for (let rr = r; rr < r + down; rr++) for (let cc = c; cc < c + across; cc++) taken.add(`${rr},${cc}`);
      c += across;
      n = Math.max(n, c);
    }
    height = r + 1;
  });
  for (const key of taken) height = Math.max(height, Number(key.split(",")[0]) + 1);
  if (!n || ![...placed.values()].some((p) => p.text)) return null;
  const cells = [];
  for (let r = 0; r < height; r++) {
    for (let c = 0; c < n; c++) {
      const p = placed.get(`${r},${c}`);
      if (p) cells.push({ text: p.text, across: Math.min(p.across, n - c), down: Math.min(p.down, height - r) });
      else cells.push(taken.has(`${r},${c}`) ? null : { text: "", across: 1, down: 1 });
    }
  }
  // A column's alignment: its first cell one column wide below the first row.
  const aligns = Array.from({ length: n }, (_, c) => {
    for (let r = 1; r < height; r++) {
      const p = placed.get(`${r},${c}`);
      if (p && p.across === 1) return p.align;
    }
    return placed.get(`0,${c}`)?.align || "l";
  });
  return { n, cells, aligns, caption: table.caption ? cellText(table.caption) : "" };
}

// Tab-separated lines (as Excel and Numbers copy cells): two lines or more, each with
// the same number of cells, at least two.
function readTsv(text) {
  const lines = (text || "").replace(/\r/g, "").replace(/\n+$/, "").split("\n");
  if (lines.length < 2) return null;
  const rows = lines.map((l) => l.split("\t"));
  const n = rows[0].length;
  if (n < 2 || rows.some((r) => r.length !== n)) return null;
  return gridFromRows(rows);
}

/** The tables on the clipboard: { tables, only (nothing else copied), doc (the HTML
 *  document, for the text around them) }, or null. */
export function clipboardTables(dt) {
  if (!dt) return null;
  const html = dt.getData("text/html") || "";
  if (/<table[\s>]/i.test(html)) {
    const doc = new DOMParser().parseFromString(html, "text/html");
    const outer = [...doc.querySelectorAll("table")].filter((t) => !t.parentElement?.closest("table"));
    const tables = outer.map(readHtmlTable);
    if (tables.some(Boolean)) {
      const rest = doc.body.cloneNode(true);
      rest.querySelectorAll("table, style, script").forEach((t) => t.remove());
      return { tables, only: !rest.textContent.trim(), doc, outer };
    }
  }
  const tsv = readTsv(dt.getData("text/plain"));
  return tsv ? { tables: [tsv], only: true } : null;
}

// The Word view: the tables, and the text around them as the editor reads pasted HTML.
function pasteTables(editor, found) {
  const { schema } = editor;
  const lines = templateLines;
  if (found.only || !found.doc) {
    insertBlocks(editor, found.tables.filter(Boolean).map((t) => tableNode(schema, t, lines)));
    return;
  }
  const marks = found.outer.map((table, i) => {
    const p = found.doc.createElement("p");
    p.textContent = `\u2063SCTABLE${i}\u2063`;
    table.replaceWith(p);
    return p;
  });
  const slice = PMDOMParser.fromSchema(schema).parseSlice(found.doc.body);
  const nodes = [];
  let placed = 0;
  slice.content.forEach((n) => {
    const m = n.isTextblock && /^\u2063SCTABLE(\d+)\u2063$/.exec(n.textContent);
    if (m) {
      const t = found.tables[Number(m[1])];
      if (t) nodes.push(tableNode(schema, t, lines));
      placed++;
    } else if (n.isBlock) nodes.push(n);
  });
  if (placed < marks.length) {
    // A table inside a list or a box: the tables alone.
    insertBlocks(editor, found.tables.filter(Boolean).map((t) => tableNode(schema, t, lines)));
    return;
  }
  insertBlocks(editor, Fragment.from(nodes).content);
}

// LaTeX for a table from plain data, in the form the parser reads back
// (writer.py table_to_latex).
const ESCAPES = { "\\": "\\textbackslash{}", "{": "\\{", "}": "\\}", "%": "\\%", "&": "\\&", "#": "\\#", $: "\\$", _: "\\_", "~": "\\textasciitilde{}", "^": "\\textasciicircum{}", "\u00a0": "~" };
const escapeLatex = (text) => [...text].map((ch) => ESCAPES[ch] ?? ch).join("");
const RULES = {
  booktabs: ["\\toprule", "\\midrule", null, "\\bottomrule"],
  rules: ["\\hline", "\\hline", null, "\\hline"],
  grid: ["\\hline", "\\hline", "\\hline", "\\hline"],
};

// As writer.py tabular_latex: the rules of the kind of lines, merged cells as
// \multicolumn and \multirow, \cmidrule or \cline under the header's spanning cells,
// a grid's rule stopping where a cell spans down across it.
export function tableLatex(grid, lines = templateLines) {
  const { n, cells } = grid;
  const height = cells.length / n;
  const aligns = Array.from({ length: n }, (_, c) => grid.aligns?.[c] || "l");
  const isGrid = lines === "grid";
  const spec = isGrid ? `|${aligns.join("|")}|` : aligns.join("");
  const [top, underHeader, between, end] = RULES[lines] || RULES.booktabs;
  const header = headerRows(grid);
  const origin = cells.map((_, i) => i);
  cells.forEach((cell, i) => {
    if (!cell) return;
    const row = Math.floor(i / n);
    const col = i % n;
    for (let r = row; r < row + cell.down; r++) for (let c = col; c < col + cell.across; c++) if (r !== row || c !== col) origin[r * n + c] = i;
  });
  const multiSpec = (col) => (isGrid ? (col === 0 ? "|" : "") + "c|" : "c");
  const runs = (cols) => {
    const out = [];
    for (const c of cols) {
      if (out.length && out[out.length - 1][1] === c) out[out.length - 1][1] = c + 1;
      else out.push([c + 1, c + 1]);
    }
    return out;
  };
  const caption = `\\caption{${escapeLatex(grid.caption?.trim() || "")}}`;
  const out = ["\\begin{table}", "\\centering", ...(captionBelow ? [] : [caption]), `\\begin{tabular}{${spec}}`, top];
  for (let r = 0; r < height; r++) {
    if (r > 0) {
      const crossed = new Set();
      for (let c = 0; c < n; c++) if (Math.floor(origin[r * n + c] / n) < r) crossed.add(c);
      if (r === header) out.push(underHeader);
      else if (isGrid) {
        const free = [...Array(n).keys()].filter((c) => !crossed.has(c));
        if (free.length === n) out.push(between);
        else if (free.length) out.push(runs(free).map(([a, b]) => `\\cline{${a}-${b}}`).join(" "));
      } else if (r < header) {
        const under = [];
        for (let c = 0; c < n; c++) {
          const i = (r - 1) * n + c;
          const cell = cells[i];
          if (cell && cell.across > 1 && Math.floor(i / n) + cell.down === r) under.push([c + 1, c + cell.across]);
        }
        const rule = lines === "booktabs" ? (a, b) => `\\cmidrule(lr){${a}-${b}}` : (a, b) => `\\cline{${a}-${b}}`;
        if (under.length) out.push(under.map(([a, b]) => rule(a, b)).join(" "));
      } else if (between) out.push(between);
    }
    const line = [];
    for (let c = 0; c < n; ) {
      const i = r * n + c;
      const o = origin[i];
      const cell = cells[o];
      if (o !== i) {
        if (Math.floor(o / n) < r && o % n === c) {
          line.push(cell.across > 1 ? `\\multicolumn{${cell.across}}{${multiSpec(c)}}{}` : "");
          c += cell.across;
        } else c += 1;
        continue;
      }
      let text = escapeLatex(cell.text || "");
      if (cell.down > 1) text = `\\multirow{${cell.down}}{*}{${text}}`;
      if (cell.across > 1) text = `\\multicolumn{${cell.across}}{${multiSpec(c)}}{${text}}`;
      line.push(text);
      c += Math.max(1, cell.across);
    }
    out.push(line.join(" & ") + " \\\\");
  }
  out.push(end, "\\end{tabular}", ...(captionBelow ? [caption] : []), "\\end{table}");
  return out.join("\n");
}

/** The LaTeX view's Insert → Table: an empty table in the template's lines. */
export function emptyTableLatex(rows, cols) {
  return tableLatex(gridFromRows(Array.from({ length: rows }, () => Array(cols).fill(""))));
}

/** The LaTeX view's paste: the tables' LaTeX when only tables were copied, else
 *  null (the text is pasted as it is). */
export function pastedTablesLatex(dt) {
  const found = clipboardTables(dt);
  if (!found || !found.only) return null;
  const tables = found.tables.filter(Boolean);
  return tables.length ? tables.map((t) => tableLatex(t)).join("\n\n") : null;
}

/** The size picker: a grid of cells, the size under the mouse, a click inserts. */
export function createTablePicker({ onPick, onClose }) {
  const MAX = 8;
  let box = null;
  const close = (refocus = true) => {
    if (!box) return;
    box.remove();
    box = null;
    document.removeEventListener("mousedown", outside, true);
    document.removeEventListener("keydown", keys, true);
    if (refocus) onClose?.();
  };
  const outside = (event) => {
    if (box && !box.contains(event.target)) close(false);
  };
  let size = [3, 3];
  let label = null;
  let cells = [];
  const show = () => {
    const [r, c] = size;
    for (const el of cells) el.classList.toggle("on", Number(el.dataset.r) < r && Number(el.dataset.c) < c);
    label.textContent = tx("editor.tables.rows_columns", { r, c });
  };
  const keys = (event) => {
    if (!box) return;
    const moves = { ArrowDown: [1, 0], ArrowUp: [-1, 0], ArrowRight: [0, 1], ArrowLeft: [0, -1] };
    if (moves[event.key]) {
      size = [Math.max(1, Math.min(MAX, size[0] + moves[event.key][0])), Math.max(1, Math.min(MAX, size[1] + moves[event.key][1]))];
      show();
    } else if (event.key === "Enter") {
      close(false);
      onPick(...size);
    } else if (event.key === "Escape") {
      close();
    } else return;
    event.preventDefault();
    event.stopPropagation();
  };
  function open(rect) {
    close(false);
    box = document.createElement("div");
    box.className = "sc-cite-menu sc-table-pick";
    const grid = document.createElement("div");
    grid.className = "sc-table-pick-grid";
    cells = [];
    for (let r = 0; r < MAX; r++) {
      for (let c = 0; c < MAX; c++) {
        const el = document.createElement("div");
        el.className = "sc-table-pick-cell";
        el.dataset.r = String(r);
        el.dataset.c = String(c);
        el.addEventListener("mouseenter", () => {
          size = [r + 1, c + 1];
          show();
        });
        el.addEventListener("mousedown", (e) => {
          e.preventDefault();
          close(false);
          onPick(r + 1, c + 1);
        });
        cells.push(el);
      }
    }
    grid.append(...cells);
    label = document.createElement("div");
    label.className = "sc-table-pick-size";
    box.append(grid, label);
    document.body.append(box);
    box.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - 240))}px`;
    const below = rect.bottom + 6;
    if (window.innerHeight - below < 240 && rect.top > 240) box.style.bottom = `${window.innerHeight - rect.top + 6}px`;
    else box.style.top = `${below}px`;
    size = [3, 3];
    show();
    document.addEventListener("mousedown", outside, true);
    document.addEventListener("keydown", keys, true);
  }
  return { open, close, isOpen: () => !!box };
}

/** How the template prints a table's caption, its lines and whether it has two
 *  columns: CSS variables and classes on the editor's element. */
export function setTableStyle(element, { tableName = "Table", tableNumbers = "arabic", tableSeparator = ": ", tableCaps = false, tableLines = "booktabs", tablePosition = "above" } = {}) {
  templateLines = tableLines;
  captionBelow = tablePosition === "below";
  element.classList.toggle("sc-tab-below", captionBelow);
  element.style.setProperty("--sc-tab-name", JSON.stringify(`${tableName} `));
  element.style.setProperty("--sc-tab-sep", JSON.stringify(tableSeparator === "\n" ? "" : tableSeparator));
  element.classList.toggle("sc-tab-roman", tableNumbers === "roman");
  element.classList.toggle("sc-tab-break", tableSeparator === "\n");
  element.classList.toggle("sc-tab-caps", !!tableCaps);
}
