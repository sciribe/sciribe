// Images in the LaTeX view (PLAN.md §12, Phase 5 step 1b): a pasted or dropped image
// file is kept in the paper as in the Word view (figure.js), and its figure written at
// the line, in the form Sciribe reads back as an image (writer.py figure_to_latex).

import { figureCaptionAbove, uploadImage } from "./figure.js";
import { NEW_EQUATION } from "./equations.js";
import { algorithmStyle, newAlgorithm } from "./algorithms.js";
import { pastedTablesLatex } from "./tables.js";

const BEGIN = "\\begin{document}";
const END = "\\end{document}";

// `wide`: across both columns of a two-column paper (a Gantt chart).
export function figureLatex(asset, wide = false) {
  const image = `\\includegraphics[width=\\${wide ? "textwidth" : "columnwidth"}]{assets/${asset}}`;
  const body = figureCaptionAbove() ? `\\caption{}\n${image}` : `${image}\n\\caption{}`;
  const env = wide ? "figure*" : "figure";
  return `\\begin{${env}}\n\\centering\n${body}\n\\end{${env}}`;
}

// The figures written between paragraphs at `pos` (or the cursor), inside the
// document's body; the cursor in the first one's caption. Not a tracked change, as in
// the Word view.
export function insertLatexFigures(view, assets, pos = null, wide = false) {
  if (!assets.length) return;
  insertLatexBlocks(view, assets.map((a) => figureLatex(a, wide)).join("\n\n"), pos);
}

/** LaTeX blocks (figures, tables: step 3b) written between paragraphs at `pos` (or
 *  the cursor), inside the body; the cursor in the first \caption{…}. */
// `cursor`: where the cursor goes in `body` (default: in its caption).
export function insertLatexBlocks(view, body, pos = null, cursor = null) {
  const { state } = view;
  const text = state.doc.toString();
  const begin = text.indexOf(BEGIN);
  const end = text.indexOf(END);
  let at = pos ?? state.selection.main.head;
  if (begin >= 0) at = Math.max(at, state.doc.lineAt(begin + BEGIN.length).to);
  if (end >= 0) at = Math.min(at, end);
  // Between paragraphs: at a blank line, else at the end of the paragraph or
  // environment the position is in (its next blank line), never inside a figure.
  let line = state.doc.lineAt(at);
  let blank = !line.text.trim();
  while (!blank && line.number < state.doc.lines) {
    const next = state.doc.line(line.number + 1);
    if (!next.text.trim() || next.text.startsWith(END)) break;
    line = next;
  }
  at = blank ? line.from : line.to;
  if (end >= 0 && at > end) at = end;
  const lead = blank ? "" : "\n\n";
  // One blank line after it: fewer when the text there starts with some.
  const after = state.doc.sliceString(at, at + 2);
  const trail = after.startsWith("\n\n") ? "" : after.startsWith("\n") ? "\n" : "\n\n";
  const insert = `${lead}${body}${trail}`;
  const caption = at + lead.length + (cursor ?? Math.max(0, body.indexOf("\\caption{") + "\\caption{".length));
  // As typed: with Track changes on, a pending insertion (step 3d).
  view.dispatch({ changes: { from: at, insert }, selection: { anchor: caption }, scrollIntoView: true, userEvent: "input.paste" });
  view.focus();
  // Again while the Insert menu fades out (it holds the focus till then).
  let tries = 0;
  const refocus = () => {
    const active = document.activeElement;
    if (!view.hasFocus && (!active || active === document.body || active.closest(".q-menu"))) view.focus();
    if (++tries < 12) setTimeout(refocus, 60);
  };
  setTimeout(refocus, 60);
}

async function insertFiles(view, files, pos) {
  const assets = [];
  for (const file of files) {
    const asset = await uploadImage(file);
    if (asset) assets.push(asset);
  }
  insertLatexFigures(view, assets, pos);
}

const hasFiles = (dt) => !!dt && [...(dt.types || [])].includes("Files");

// Paste and drop of image files (CodeMirror would insert a file's bytes as text).
export function attachLatexImages(view) {
  const onDragOver = (event) => {
    if (!hasFiles(event.dataTransfer)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  };
  const onDrop = (event) => {
    const files = [...(event.dataTransfer?.files || [])];
    if (!files.length) return;
    event.preventDefault();
    event.stopPropagation();
    const pos = view.posAtCoords({ x: event.clientX, y: event.clientY });
    insertFiles(view, files, pos);
  };
  const onPaste = (event) => {
    // Only tables copied (Word, Excel, a web page, tab-separated text): their LaTeX
    // (step 3b), before the picture Excel puts beside them.
    const tables = pastedTablesLatex(event.clipboardData);
    if (tables) {
      event.preventDefault();
      event.stopPropagation();
      insertLatexBlocks(view, tables);
      return;
    }
    const files = [...(event.clipboardData?.files || [])];
    if (!files.length) return;
    event.preventDefault();
    event.stopPropagation();
    insertFiles(view, files, null);
  };
  view.dom.addEventListener("dragover", onDragOver, true);
  view.dom.addEventListener("drop", onDrop, true);
  view.dom.addEventListener("paste", onPaste, true);
  return {
    insert: (assets, wide = false) => insertLatexFigures(view, assets, null, wide),
    insertTable: (latex) => insertLatexBlocks(view, latex),
    // Insert → Equation (step 4a-1): an equation, the cursor on its empty line (the
    // preview and the paper's LaTeX leave a blank line in maths out, step 4a-3).
    // Insert → Theorem/proof (step 4b-1): a theorem, the cursor on its empty line.
    insertStatement: () => insertLatexBlocks(view, "\\begin{theorem}\n\n\\end{theorem}", null, "\\begin{theorem}\n".length),
    // Insert → Algorithm (pseudocode) (step 4c-1): in the style the paper's algorithms
    // are written in, the cursor in its caption.
    insertAlgorithm: () => insertLatexBlocks(view, newAlgorithm(algorithmStyle(view.state.doc.toString()))),
    insertEquation: () => insertLatexBlocks(view, NEW_EQUATION.replace("\n", "\n\n"), null, NEW_EQUATION.indexOf("\n") + 1),
    destroy() {
      view.dom.removeEventListener("dragover", onDragOver, true);
      view.dom.removeEventListener("drop", onDrop, true);
      view.dom.removeEventListener("paste", onPaste, true);
    },
  };
}
