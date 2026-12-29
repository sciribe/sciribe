// The blocks an AI action's selection holds (Phase 5 step 6a-1b): figures (charts and
// images), tables, equations, algorithms and theorems, described for the AI, which
// otherwise gets only the selection's text (a figure's caption at most, an equation not
// at all). Python adds what it keeps itself: a chart's data, an image for models that
// can see it (ai_blocks.py).

import { footnoteNumbers } from "./footnote.js";
import { targetLabel, wordTargets } from "./xref.js";

import { tx } from "./text.js";
const DEFAULT_STYLE = { name: "Figure", sectionName: "Section", sectionNumbers: "arabic" };
const MAX_BLOCKS = 12;
const MAX_ROWS = 200;

// A table's cells as rows of text (its caption is its first child).
function tableRows(node) {
  const rows = [];
  node.descendants((child) => {
    if (child.type.name === "tableRow") {
      const cells = [];
      child.forEach((cell) => cells.push(cell.textContent.trim()));
      if (rows.length < MAX_ROWS) rows.push(cells);
      return false;
    }
    return true;
  });
  return rows;
}

// A statement's body as text, its equations as their LaTeX.
function statementText(node) {
  const parts = [];
  node.descendants((child) => {
    if (child.type.name === "latexBlock") {
      parts.push(child.attrs.source || "");
      return false;
    }
    if (child.isTextblock) {
      parts.push(child.textContent);
      return false;
    }
    return true;
  });
  return parts.join("\n").trim();
}

/** A footnote's text as the model reads it: citations and maths as their LaTeX. */
export function footnoteText(node) {
  let text = "";
  node.forEach((child) => {
    if (child.marks.some((m) => m.type.name === "deletion")) return;
    text += child.isText ? child.text : child.attrs.source || "";
  });
  return text.trim();
}

/** The blocks wholly inside from…to (or the block selected), described: [{ kind,
 *  label, caption, … }], in the paper's order. */
export function selectionBlocks(editor, from, to) {
  const { doc } = editor.state;
  const style = editor.sciribeXrefStyle || DEFAULT_STYLE;
  // Numbers as the paper prints them, by block id (an equation: its first number).
  const labels = new Map();
  for (const t of wordTargets(doc, style)) {
    if (t.kind !== "section" && t.id && !labels.has(t.id)) labels.set(t.id, targetLabel(t, style));
  }
  const out = [];
  let numbers = null;
  doc.nodesBetween(from, to, (node, pos) => {
    if (out.length >= MAX_BLOCKS) return false;
    const name = node.type.name;
    const inside = pos >= from && pos + node.nodeSize <= to;
    if (name === "footnote") {
      // Step 7a-2: its number (its marker in the passage, ⟦fn2⟧) and its text.
      numbers = numbers || footnoteNumbers(doc);
      const number = numbers.get(pos);
      if (inside && number) out.push({ kind: "footnote", label: tx("editor.ai_blocks.footnote", { number }), number, text: footnoteText(node) });
      return false;
    }
    if (!["figure", "tableFigure", "latexBlock", "statement"].includes(name)) return true;
    if (!inside) return name !== "latexBlock"; // partly selected: its text, as typed
    const label = labels.get(node.attrs.id) || "";
    if (name === "figure") {
      out.push({ kind: "figure", label, caption: node.textContent.trim(), key: node.attrs.key || "", asset: node.attrs.asset || "" });
    } else if (name === "tableFigure") {
      out.push({ kind: "table", label, caption: node.child(0).textContent.trim(), key: node.attrs.key || "", rows: tableRows(node) });
    } else if (name === "latexBlock") {
      const source = node.attrs.source || "";
      const kind = /\\begin\{algorithm/.test(source) ? "algorithm" : label ? "equation" : "latex";
      out.push({ kind, label, source });
    } else {
      out.push({ kind: "statement", label, env: node.attrs.env || "theorem", name: node.attrs.title || "", text: statementText(node) });
    }
    return false;
  });
  return out;
}

const BLOCK_TYPES = ["figure", "tableFigure", "latexBlock", "statement"];

/** Whether from…to is only whole blocks, with no text of its own outside them (a
 *  chart or an equation clicked): the AI bar then offers Explain and Ask only. */
export function isBlockOnly(doc, from, to) {
  if (from >= to) return false;
  let blocks = 0;
  let text = false;
  doc.nodesBetween(from, to, (node, pos) => {
    if (text) return false;
    const name = node.type.name;
    if (BLOCK_TYPES.includes(name) || name === "footnote") {
      if (pos >= from && pos + node.nodeSize <= to) {
        blocks += 1;
        return false;
      }
      return name !== "latexBlock" && name !== "footnote";
    }
    if (node.isText && node.text.slice(Math.max(0, from - pos), Math.max(0, to - pos)).trim()) text = true;
    return true;
  });
  return blocks > 0 && !text;
}

// The LaTeX view's blocks: environments shown as blocks in the Word view.
const LATEX_BLOCK = String.raw`\\begin\{(figure|table|equation|align|gather|multline|flalign|alignat|algorithm|theorem|lemma|proposition|corollary|definition|remark|example|proof)\*?\}[\s\S]*?\\end\{\1\*?\}`;
const LATEX_ONLY = new RegExp(`^\\s*(?:${LATEX_BLOCK}\\s*)+$`);

/** Whether the LaTeX view's selected text is only whole such environments. */
export const isLatexBlockOnly = (text) => LATEX_ONLY.test(text);

/** The text of from…to for the AI's context, other blocks in it shown as one line
 *  each, marked as blocks ("[Fig. 1: its caption]"), not as bare text the model could
 *  take for the passage. `textOf(from, to)` gives a stretch's visible text. */
export function contextText(editor, from, to, textOf) {
  const { doc } = editor.state;
  const style = editor.sciribeXrefStyle || DEFAULT_STYLE;
  const labels = new Map();
  for (const t of wordTargets(doc, style)) {
    if (t.kind !== "section" && t.id && !labels.has(t.id)) labels.set(t.id, targetLabel(t, style));
  }
  const parts = [];
  let at = from;
  doc.nodesBetween(from, to, (node, pos) => {
    const name = node.type.name;
    if (!BLOCK_TYPES.includes(name) || pos < from || pos + node.nodeSize > to) return true;
    if (pos > at) parts.push(textOf(at, pos));
    const label = labels.get(node.attrs.id) || "";
    const short = (text) => (text.length > 160 ? `${text.slice(0, 160)}…` : text);
    let marker;
    if (name === "figure") marker = `${label || "Figure"}: ${short(node.textContent.trim()) || "no caption"}`;
    else if (name === "tableFigure") marker = `${label || "Table"}: ${short(node.child(0).textContent.trim()) || "no caption"}`;
    else if (name === "statement") marker = `${label || "Statement"}: ${short(statementText(node))}`;
    else {
      const source = node.attrs.source || "";
      const caption = /\\caption\{([^{}]*)\}/.exec(source)?.[1];
      marker = /\\begin\{algorithm/.test(source) ? `${label || "Algorithm"}: ${caption || ""}` : `${label ? `Equation ${label}` : "LaTeX"}: ${short(source.replace(/\s+/g, " ").trim())}`;
    }
    parts.push(`[${marker.trim()}]`);
    at = pos + node.nodeSize;
    return false;
  });
  if (to > at) parts.push(textOf(at, to));
  return parts
    .map((p) => p.trim())
    .filter(Boolean)
    .join("\n");
}
