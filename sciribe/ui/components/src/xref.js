// Cross-references (PLAN.md §12, Phase 5 step 2a): "Fig. 2" and "Section III" chips in
// the Word view, Fig.~\ref{fig:key} in LaTeX. Figures and sections are numbered here as
// the template numbers them, so the chips follow as the paper changes.

import { TextSelection } from "@tiptap/pm/state";
import { figureKey } from "./figure.js";
import { THEOREMS } from "./latex_structures.js";
import { numberedLines } from "./latex_render.js";
import { editSource } from "./source_changes.js";
import { NO_TRACK } from "./track_edits.js";

import { tx } from "./text.js";
// Fig.~\ref{fig:a} or a bare \ref{fig:a}; an equation's \eqref{eq:a}, maybe with a
// name (Eq.~\eqref{eq:a}, step 4a-2): { name, key, eq }.
const XREF = /^(?:([A-Z][A-Za-z]*\.?)~)?\\(ref|eqref)\{([^{}\\]+)\}$/;
export function parseXref(source) {
  const m = XREF.exec(source || "");
  return m ? { name: m[1] || "", key: m[3].trim(), eq: m[2] === "eqref" } : null;
}

const ROMAN = [
  [1000, "M"], [900, "CM"], [500, "D"], [400, "CD"], [100, "C"], [90, "XC"],
  [50, "L"], [40, "XL"], [10, "X"], [9, "IX"], [5, "V"], [4, "IV"], [1, "I"],
];
function roman(n) {
  let out = "";
  for (const [v, s] of ROMAN) while (n >= v) { out += s; n -= v; }
  return out;
}

// A section's number as \ref prints it: IEEEtran III, III-A, III-A1; article 3, 3.1, 3.1.1.
export function sectionNumber(counts, level, style) {
  const [a, b, c] = counts;
  if (style === "roman") {
    if (level === 1) return roman(a);
    const letter = String.fromCharCode(64 + Math.min(b, 26));
    return level === 2 ? `${roman(a)}-${letter}` : `${roman(a)}-${letter}${c}`;
  }
  return counts.slice(0, level).join(".");
}

// What can be referred to in the Word view, in order: figures and sections, each with
// its kind, number, text, key and position.
export function wordTargets(doc, style) {
  const out = [];
  let figure = 0;
  let table = 0;
  const counts = [0, 0, 0];
  let equation = 0;
  const statementNumber = statementCounter(style);
  // Each numbered line of an equation (step 4a-2); one deleted as a whole has none.
  const equations = (node, pos) =>
    numberedLines(node.attrs.source || "").forEach((line, index) => {
      equation += 1;
      out.push({ kind: "equation", number: String(equation), text: line.text, key: line.label, pos, line: index, id: node.attrs.id });
    });
  let algorithm = 0;
  doc.forEach((node, pos) => {
    // A figure or table pending deletion is gone, as in the PDF (step 3d).
    if (node.attrs?.change?.kind === "deletion") return;
    if (node.type.name === "latexBlock" && ALGORITHM_BLOCK.test(node.attrs.source || "")) {
      // An algorithm (step 4c-2); one deleted as a whole is gone.
      const { source = "", changes = [] } = node.attrs;
      if (!source.trim() && changes.length) return;
      algorithm += 1;
      out.push({ kind: "algorithm", number: String(algorithm), text: plain(algorithmCaption(source)), key: algorithmKey(source), pos, id: node.attrs.id });
      return;
    }
    if (node.type.name === "latexBlock") return equations(node, pos);
    if (node.type.name === "figure") {
      figure += 1;
      out.push({ kind: "figure", number: String(figure), text: node.textContent, key: node.attrs.key || "", pos, id: node.attrs.id });
    } else if (node.type.name === "tableFigure") {
      table += 1;
      out.push({ kind: "table", number: tableNumber(table, style), text: node.child(0).textContent, key: node.attrs.key || "", pos, id: node.attrs.id });
    } else if (node.type.name === "statement") {
      // A theorem, lemma… (step 4b-2); a proof has no number to refer to.
      const { env, title, key } = node.attrs;
      if (env !== "proof" && THEOREMS[env]) {
        out.push({ kind: "statement", env, number: String(statementNumber(env)), text: statementText(title, node.textBetween(0, node.content.size, " ", " ")), key: key || "", pos, id: node.attrs.id });
      }
      // Its equations (step 4b-1b).
      node.forEach((child, offset) => child.type.name === "latexBlock" && equations(child, pos + 1 + offset));
    } else if (node.type.name === "heading") {
      const level = Math.min(3, Math.max(1, node.attrs.level || 1));
      counts[level - 1] += 1;
      for (let l = level; l < 3; l++) counts[l] = 0;
      out.push({ kind: "section", level, number: sectionNumber(counts, level, style.sectionNumbers), text: node.textContent, key: node.attrs.key || "", pos, id: node.attrs.id });
    }
  });
  return out;
}

// The same from the LaTeX view's text: \section…{…}\label{…} and figures with their
// \caption and \label.
export function latexTargets(text, style) {
  const out = [];
  const begin = text.indexOf("\\begin{document}");
  const body = begin >= 0 ? begin : 0;
  const re = /\\(section|subsection|subsubsection)\*?\s*\{|\\begin\{(figure|table)\*?\}|\\begin\{(equation|align|gather|multline|flalign|alignat)\}|\\begin\{(algorithm\*?|algorithm2e)\}|\\begin\{([A-Za-z]+)\}/g;
  re.lastIndex = body;
  let figure = 0;
  let table = 0;
  let equation = 0;
  const counts = [0, 0, 0];
  const statementNumber = statementCounter(style);
  let algorithm = 0;
  let m;
  while ((m = re.exec(text))) {
    if (m[4]) {
      // An algorithm (step 4c-2): its caption, its \label after the caption.
      const end = text.indexOf(`\\end{${m[4]}}`, m.index);
      const chunk = text.slice(m.index, end < 0 ? text.length : end);
      const cap = /\\caption\{/.exec(chunk);
      const caption = cap ? group(chunk, cap.index + cap[0].length - 1) : null;
      algorithm += 1;
      out.push({
        kind: "algorithm",
        at: m.index,
        number: String(algorithm),
        text: caption ? plain(caption.inner) : "",
        key: algorithmKey(chunk),
        labelAt: m.index + algorithmLabelAt(chunk),
      });
      continue;
    }
    if (m[5]) {
      // A theorem, lemma… (step 4b-2): its [name] and \label right after \begin.
      const env = m[5];
      if (env === "proof" || env === "IEEEproof" || !THEOREMS[env]) continue;
      const close = text.indexOf(`\\end{${env}}`, m.index);
      const head = /^(\[[^\]]*\])?(\s*\\label\{([^{}\\]+)\})?/.exec(text.slice(m.index + m[0].length));
      const body = text.slice(m.index + m[0].length + head[0].length, close < 0 ? undefined : close);
      out.push({
        kind: "statement",
        env,
        at: m.index,
        number: String(statementNumber(env)),
        text: statementText(head[1] ? head[1].slice(1, -1) : "", plain(body)),
        key: head[3] ? head[3].trim() : "",
        labelAt: m.index + m[0].length + (head[1] ? head[1].length : 0),
      });
      continue;
    }
    if (m[3]) {
      // An equation's numbered lines (step 4a-2); a \label goes at a line's end.
      const close = text.indexOf(`\\end{${m[3]}}`, m.index);
      if (close < 0) continue;
      const source = text.slice(m.index, close + `\\end{${m[3]}}`.length);
      for (const line of numberedLines(source)) {
        equation += 1;
        out.push({ kind: "equation", at: m.index, number: String(equation), text: line.text, key: line.label, labelAt: m.index + line.labelAt });
      }
      continue;
    }
    if (m[0].startsWith("\\begin")) {
      const kind = m[2];
      const end = text.indexOf(`\\end{${kind}`, m.index);
      const chunk = text.slice(m.index, end < 0 ? text.length : end);
      const cap = /\\caption\{/.exec(chunk);
      const caption = cap ? group(chunk, cap.index + cap[0].length - 1) : null;
      const label = /\\label\{([^{}\\]+)\}/.exec(chunk);
      const isTable = kind === "table";
      if (isTable) table += 1;
      else figure += 1;
      out.push({
        kind: isTable ? "table" : "figure",
        at: m.index,
        number: isTable ? tableNumber(table, style) : String(figure),
        text: caption ? plain(caption.inner) : "",
        key: label ? label[1].trim() : "",
        // Where a \label goes: after the caption's closing brace.
        labelAt: caption ? m.index + caption.end : null,
      });
    } else {
      const level = { section: 1, subsection: 2, subsubsection: 3 }[m[1]];
      counts[level - 1] += 1;
      for (let l = level; l < 3; l++) counts[l] = 0;
      const title = group(text, m.index + m[0].length - 1);
      const after = title ? text.slice(title.end).match(/^\\label\{([^{}\\]+)\}/) : null;
      out.push({
        kind: "section",
        level,
        number: sectionNumber(counts, level, style.sectionNumbers),
        text: title ? plain(title.inner) : "",
        key: after ? after[1].trim() : "",
        labelAt: title ? title.end : null,
      });
    }
  }
  return out;
}

// A {…} group from its opening brace: its inside, and the index just after its "}".
export function group(text, open) {
  let depth = 0;
  for (let i = open; i < text.length; i++) {
    if (text[i] === "\\") i++;
    else if (text[i] === "{") depth++;
    else if (text[i] === "}" && --depth === 0) return { inner: text.slice(open + 1, i), end: i + 1 };
  }
  return null;
}

const plain = (latex) => latex.replace(/\\[A-Za-z]+\*?(\[[^\]]*\])?\{([^{}]*)\}/g, "$2").replace(/\\[A-Za-z]+\*?/g, "").replace(/[{}~]/g, " ").replace(/\s+/g, " ").trim();

// A table's number as \ref prints it: IEEEtran I, II; article 1, 2 (step 3c).
const tableNumber = (n, style) => (style.tableNumbers === "roman" ? roman(n) : String(n));

const PREFIXES = { figure: "fig", table: "tab", section: "sec", equation: "eq", algorithm: "alg" };

// An algorithm's block (step 4c-2) and its caption's text.
const ALGORITHM_BLOCK = /^\s*\\begin\{(algorithm\*?|algorithm2e)\}/;
function algorithmCaption(source) {
  const cap = /\\caption\s*\{/.exec(source);
  return cap ? group(source, cap.index + cap[0].length - 1)?.inner || "" : "";
}
// Where the algorithm's own \label goes: after its caption, else after \begin{…}.
function algorithmLabelAt(source) {
  const cap = /\\caption\s*\{/.exec(source);
  const g = cap ? group(source, cap.index + cap[0].length - 1) : null;
  return g ? g.end : (ALGORITHM_BLOCK.exec(source)?.[0].length ?? 0);
}
// Its head: up to its steps; a \label inside them is a line's, not the algorithm's.
function algorithmHead(source) {
  const steps = source.indexOf("\\begin{algorithmic}");
  if (steps >= 0) return steps;
  let at = algorithmLabelAt(source); // algorithm2e: through the labels after the caption
  for (let m; (m = /^\s*\\label\{[^{}]*\}/.exec(source.slice(at))); ) at += m[0].length;
  return at;
}
/** The algorithm's key: its own \label, "" without one. */
export function algorithmKey(source) {
  const m = /\\label\{([^{}\\]+)\}/.exec(source.slice(0, algorithmHead(source)));
  return m ? m[1].trim() : "";
}

// The algorithm's source with `key` as its one \label, after its caption (or its
// \begin line without one). Labels of its lines are kept.
export function withAlgorithmKey(source, key) {
  const head = algorithmHead(source);
  const clean = source.slice(0, head).replace(/[ \t]*\\label\{[^{}]*\}/g, "") + source.slice(head);
  if (!key) return clean;
  const at = algorithmLabelAt(clean);
  return `${clean.slice(0, at)}\\label{${key}}${clean.slice(at)}`;
}
// Statements' keys (step 4b-2): thm:, lem:… as papers write them.
const STATEMENT_PREFIXES = { theorem: "thm", lemma: "lem", corollary: "cor", proposition: "prop", definition: "def", remark: "rem", example: "ex", conjecture: "conj", assumption: "asm" };

// Statements numbered as LaTeX does: each environment its own counter, or with the
// template's shared numbering one for all (as statements.js draws them).
function statementCounter(style) {
  const counters = new Map();
  return (env) => {
    const counter = style.statementNumbering === "shared" ? "*" : env;
    const n = (counters.get(counter) || 0) + 1;
    counters.set(counter, n);
    return n;
  };
}

// What a statement shows in the picker: its name, else its first words.
const statementText = (title, body) => (title.trim() ? `${title.trim()} — ` : "") + body.replace(/\s+/g, " ").trim().slice(0, 120);

export function targetName(target, style) {
  // An equation: "(1)" alone, or with the template's name ("Eq. (1)").
  if (target.kind === "equation") return style.equationRefName || "";
  if (target.kind === "figure") return style.name || "Figure";
  if (target.kind === "table") return style.tableRefName || "Table";
  if (target.kind === "statement") return THEOREMS[target.env]?.[0] || "Theorem";
  if (target.kind === "algorithm") return "Algorithm"; // as the algorithm package prints it
  return style.sectionName || "Section";
}

// A key for a target without one: fig: or sec: and its first words, not one taken.
export function newKey(target, taken) {
  if (target.kind === "statement") {
    const prefix = STATEMENT_PREFIXES[target.env] || target.env;
    return figureKey(target.text.replace(/ — .*/, "") || target.env, taken, prefix);
  }
  return figureKey(target.text, taken, PREFIXES[target.kind]);
}

// How a target reads: "Fig. 2", "Section III", an equation "(1)" or "Eq. (1)".
export function targetLabel(target, style) {
  const name = targetName(target, style);
  const number = target.kind === "equation" ? `(${target.number})` : target.number;
  return name ? `${name} ${number}` : number;
}

// The reference written for a target: Fig.~\ref{key}, (Eq.~)\eqref{key}.
function refSource(target, style, key) {
  const name = targetName(target, style);
  const command = target.kind === "equation" ? "eqref" : "ref";
  return `${name ? `${name}~` : ""}\\${command}{${key}}`;
}

// The chip's text: the name it was written with and the number of its target now.
export function xrefLabel(source, numbers) {
  const x = parseXref(source);
  if (!x) return null;
  const found = numbers.get(x.key);
  const number = x.eq ? `(${found ?? "??"})` : found ?? "??";
  return { text: `${x.name ? `${x.name} ` : ""}${number}`, missing: found == null, key: x.key };
}

// A \label put at an equation's line (step 4a-2): its source with it.
export function withLabel(source, labelAt, key) {
  return `${source.slice(0, labelAt)} \\label{${key}}${source.slice(labelAt)}`;
}

/** The picker: like the citation one, figures and sections by number and text. */
export function createXrefPicker({ targets, style, onPick, onClose }) {
  let box = null;
  let input = null;
  let list = null;
  let shown = [];
  let active = 0;
  const close = (refocus = true) => {
    if (!box) return;
    box.remove();
    box = null;
    document.removeEventListener("mousedown", outside, true);
    if (refocus) onClose?.();
  };
  const outside = (event) => {
    if (box && !box.contains(event.target)) close(false);
  };
  const pick = (i) => {
    const t = shown[i];
    if (!t) return;
    close(false);
    onPick(t);
  };
  const label = (t) => targetLabel(t, style);
  function draw() {
    const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
    const all = targets();
    shown = all.filter((t) => words.every((w) => `${label(t)} ${t.text} ${t.key}`.toLowerCase().includes(w)));
    active = Math.min(active, Math.max(shown.length - 1, 0));
    list.replaceChildren();
    if (!shown.length) {
      const empty = document.createElement("div");
      empty.className = "sc-pick-empty";
      empty.textContent = all.length ? tx("editor.xref.nothing_matches") : tx("editor.xref.the_paper_has_no_figures");
      list.append(empty);
    }
    shown.forEach((t, i) => {
      const row = document.createElement("div");
      row.className = "sc-pick-item sc-xref-item" + (i === active ? " active" : "");
      const who = document.createElement("div");
      who.className = "sc-pick-who";
      who.textContent = label(t);
      if (t.key) {
        const key = document.createElement("span");
        key.className = "sc-cite-key";
        key.textContent = t.key;
        who.append(key);
      }
      const title = document.createElement("div");
      title.className = "sc-pick-title";
      title.textContent = t.text || ({ section: tx("editor.xref.no_heading_text"), equation: tx("editor.xref.empty_equation") }[t.kind] || tx("editor.xref.no_caption_yet"));
      if (t.kind === "equation") title.classList.add("sc-xref-math");
      if (t.kind === "section" && t.level > 1) title.style.paddingLeft = `${(t.level - 1) * 12}px`;
      row.append(who, title);
      row.addEventListener("mousedown", (event) => {
        event.preventDefault();
        pick(i);
      });
      row.addEventListener("mousemove", () => {
        if (active === i) return;
        active = i;
        list.querySelectorAll(".sc-pick-item").forEach((el, j) => el.classList.toggle("active", j === i));
      });
      list.append(row);
    });
    list.querySelector(".active")?.scrollIntoView({ block: "nearest" });
  }
  function open(rect) {
    close(false);
    box = document.createElement("div");
    box.className = "sc-cite-menu sc-pick sc-xref-pick";
    input = document.createElement("input");
    input.className = "sc-pick-input";
    input.placeholder = tx("editor.xref.search_figures_tables_equations_theorems");
    input.spellcheck = false;
    list = document.createElement("div");
    list.className = "sc-pick-list";
    box.append(input, list);
    document.body.append(box);
    const width = 460;
    box.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - width - 8))}px`;
    const below = rect.bottom + 6;
    const room = window.innerHeight - below;
    if (room < 260 && rect.top > room) box.style.bottom = `${window.innerHeight - rect.top + 6}px`;
    else box.style.top = `${below}px`;
    input.addEventListener("input", () => {
      active = 0;
      draw();
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (!shown.length) return;
        active = (active + (event.key === "ArrowDown" ? 1 : -1) + shown.length) % shown.length;
        draw();
      } else if (event.key === "Enter" || event.key === "Tab") {
        event.preventDefault();
        pick(active);
      } else if (event.key === "Escape") {
        event.preventDefault();
        close();
      }
      event.stopPropagation();
    });
    document.addEventListener("mousedown", outside, true);
    active = 0;
    draw();
    input.focus();
  }
  return { open, close, isOpen: () => !!box };
}

// A space before the chip when it follows a word.
const needsSpace = (before) => !!before && !/[\s(\[{~\u00a0]$/.test(before);

/** The Word view: the target given a key if it has none, the chip at the cursor. */
export function insertWordXref(editor, target, style, at) {
  const { state } = editor;
  let key = target.key;
  const tr = state.tr;
  if (!key) {
    const taken = new Set(wordTargets(state.doc, style).map((t) => t.key).filter(Boolean));
    key = newKey(target, taken);
    const node = state.doc.nodeAt(target.pos);
    if (target.kind === "equation") {
      // The \label at the end of the equation's line (step 4a-2).
      const line = numberedLines(node.attrs.source)[target.line];
      const source = withLabel(node.attrs.source, line.labelAt, key);
      const added = source.length - node.attrs.source.length;
      // Pending changes after it move; one around it (a new equation) takes it in.
      const changes = (node.attrs.changes || []).map((c) => (c.from >= line.labelAt ? { ...c, from: c.from + added, to: c.to + added } : c.to > line.labelAt ? { ...c, to: c.to + added } : c));
      tr.setNodeMarkup(target.pos, undefined, { ...node.attrs, source, changes });
    } else if (target.kind === "algorithm") {
      // The \label after its caption (step 4c-2), pending changes kept in place.
      const source = withAlgorithmKey(node.attrs.source, key);
      const { changes } = editSource(node.attrs.source, node.attrs.changes || [], source, null);
      tr.setNodeMarkup(target.pos, undefined, { ...node.attrs, source, changes });
    } else tr.setNodeMarkup(target.pos, undefined, { ...node.attrs, key });
  }
  const pos = tr.mapping.map(at);
  const $pos = tr.doc.resolve(pos);
  // After text, or right after another piece (a chip): a space between them.
  const before = $pos.nodeBefore?.isText ? $pos.nodeBefore.text : $pos.nodeBefore?.type.name === "latexInline" ? "}" : "";
  const chip = state.schema.nodes.latexInline.create({ source: refSource(target, style, key) });
  const nodes = needsSpace(before) ? [state.schema.text(" "), chip] : [chip];
  tr.insert(pos, nodes);
  const end = pos + nodes.reduce((n, x) => n + x.nodeSize, 0);
  tr.setSelection(TextSelection.create(tr.doc, end)).scrollIntoView();
  editor.view.dispatch(tr);
  editor.view.focus();
}

/** The LaTeX view: a \label after the target's caption or heading if it has none, and
 *  Fig.~\ref{key} at the cursor. */
export function insertLatexXref(view, target, style, at) {
  const text = view.state.doc.toString();
  let key = target.key;
  const changes = [];
  if (!key) {
    const taken = new Set(latexTargets(text, style).map((t) => t.key).filter(Boolean));
    key = newKey(target, taken);
    if (target.labelAt != null) changes.push({ from: target.labelAt, insert: `${target.kind === "equation" ? " " : ""}\\label{${key}}` });
  }
  const before = text.slice(Math.max(0, at - 1), at);
  const ref = `${needsSpace(before) ? " " : ""}${refSource(target, style, key)}`;
  changes.push({ from: at, insert: ref });
  const set = view.state.changes(changes);
  view.dispatch({ changes: set, selection: { anchor: set.mapPos(at, 1) }, scrollIntoView: true });
  view.focus();
}

// Step 2b: references renamed, as core/document/xref.py does it for the LaTeX view.
const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const REF_KIN = String.raw`\\(?:ref|autoref|cref|Cref|pageref|eqref|nameref)\{`;

/** References to key `old` pointed at `key`. */
export const keyRewrite = (old, key) => {
  const re = new RegExp(`(${REF_KIN})\\s*${escape(old)}\\s*\\}`, "g");
  return (text) => text.replace(re, (_m, open) => `${open}${key}}`);
};

/** "Fig.~\ref{…}" written "Figure~\ref{…}" (only the figure name, as a word). */
export const nameRewrite = (old, name) => {
  const re = new RegExp(`(?<![A-Za-z])${escape(old)}~(?=\\\\ref\\{)`, "g");
  return (text) => (old === name ? text : text.replace(re, `${name}~`));
};

/** Every reference in the Word view rewritten on `tr`: the inline LaTeX pieces (the
 *  chips) and LaTeX blocks without pending changes. Whether any changed. */
export function rewriteRefs(tr, rewrite) {
  let changed = false;
  tr.doc.descendants((node, pos) => {
    const kind = node.type.name;
    if (kind !== "latexInline" && !(kind === "latexBlock" && !(node.attrs.changes || []).length)) return;
    const source = rewrite(node.attrs.source || "");
    if (source === node.attrs.source) return;
    tr.setNodeMarkup(pos, undefined, { ...node.attrs, source });
    changed = true;
  });
  return changed;
}

// What a key may hold: letters, digits and : - _ . (as Sciribe writes them).
export const KEY = /^[A-Za-z0-9:_.-]+$/;

// Why `key` can't be the key of the block at `pos` (taken by a figure, a table, a
// section or an equation's \label), or null.
function keyTaken(doc, pos, key) {
  let owner = null;
  doc.descendants((n, p) => {
    if (owner || p === pos) return !owner;
    if (n.attrs?.key === key) owner = n;
    else if (n.type.name === "latexBlock" && new RegExp(`\\\\label\\{\\s*${escape(key)}\\s*\\}`).test(n.attrs.source || "")) owner = n;
    return !owner;
  });
  if (!owner) return null;
  const statement = owner.type.name === "statement" ? `a ${(THEOREMS[owner.attrs.env]?.[0] || "statement").toLowerCase()}` : null;
  const algorithm = owner.type.name === "latexBlock" && ALGORITHM_BLOCK.test(owner.attrs.source || "") ? tx("editor.xref.an_algorithm") : null;
  const what = statement || algorithm || { figure: "a figure", tableFigure: "a table", latexBlock: tx("editor.xref.an_equation") }[owner.type.name] || tx("editor.xref.the_section", { value: owner.textContent.slice(0, 40) });
  return tx("editor.xref.is_already_the_key_of", { key, what });
}

// An equation's key (step 4a-2): its \label, for an equation with one number.
export function equationKey(source) {
  return /\\label\{([^}]*)\}/.exec(source || "")?.[1]?.trim() || "";
}

// The equation's source with `key` as its one \label, at the end of its body.
export function withEquationKey(source, key) {
  const end = source.search(/\\end\{equation\}\s*$/);
  if (end < 0) return source;
  const body = source.slice(0, end).replace(/\s*\\label\{[^}]*\}/g, "").replace(/\s+$/, "");
  return `${body}${key ? ` \\label{${key}}` : ""}\n${source.slice(end)}`;
}

/** The equation at `pos` given `key`, every reference renamed, as one step. Null when
 *  done, else why not (step 4a-2). */
export function renameEquationKey(editor, pos, key) {
  const { state } = editor;
  const node = state.doc.nodeAt(pos);
  if (!node) return null;
  const old = equationKey(node.attrs.source);
  key = key.trim();
  if (key === old) return null;
  if (!key && old) return tx("editor.xref.equation_keeps_key");
  if (!KEY.test(key)) return tx("editor.latex_assets.a_key_has_letters_digits");
  const taken = keyTaken(state.doc, pos, key);
  if (taken) return taken;
  const next = withEquationKey(node.attrs.source, key);
  const { changes } = editSource(node.attrs.source, node.attrs.changes || [], next, null);
  const tr = state.tr.setNodeMarkup(pos, undefined, { ...node.attrs, source: next, changes });
  if (old) rewriteRefs(tr, keyRewrite(old, key));
  editor.view.dispatch(tr.setMeta(NO_TRACK, true));
  return null;
}

/** The algorithm at `pos` given `key` (step 4c-2), every reference renamed, as one
 *  step. Null when done, else why not. */
export function renameAlgorithmKey(editor, pos, key) {
  const { state } = editor;
  const node = state.doc.nodeAt(pos);
  if (!node) return null;
  const old = algorithmKey(node.attrs.source);
  key = key.trim();
  if (key === old) return null;
  if (!key && old) return tx("editor.xref.algorithm_keeps_key");
  if (!KEY.test(key)) return tx("editor.latex_assets.a_key_has_letters_digits");
  const taken = keyTaken(state.doc, pos, key);
  if (taken) return taken;
  const next = withAlgorithmKey(node.attrs.source, key);
  const { changes } = editSource(node.attrs.source, node.attrs.changes || [], next, null);
  const tr = state.tr.setNodeMarkup(pos, undefined, { ...node.attrs, source: next, changes });
  if (old) rewriteRefs(tr, keyRewrite(old, key));
  editor.view.dispatch(tr.setMeta(NO_TRACK, true));
  return null;
}

/** The figure at `pos` given `key`, every reference to its old key renamed, as one
 *  step Undo takes back. Null when done, else why not. */
export function renameFigureKey(editor, pos, key) {
  const { state } = editor;
  const node = state.doc.nodeAt(pos);
  if (!node) return null;
  const old = node.attrs.key || "";
  key = key.trim();
  if (key === old) return null;
  if (!key) return tx({ tableFigure: "editor.xref.table_keeps_key", statement: "editor.xref.statement_keeps_key" }[node.type.name] || "editor.xref.figure_keeps_key");
  if (!KEY.test(key)) return tx("editor.latex_assets.a_key_has_letters_digits");
  const taken = keyTaken(state.doc, pos, key);
  if (taken) return taken;
  const tr = state.tr.setNodeMarkup(pos, undefined, { ...node.attrs, key });
  if (old) rewriteRefs(tr, keyRewrite(old, key));
  editor.view.dispatch(tr.setMeta(NO_TRACK, true));
  return null;
}
