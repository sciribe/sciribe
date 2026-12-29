// Equations in the Word view (Phase 5 step 4a-1). An equation stays what it was: a
// LaTeX block whose source is one display-maths environment (so the LaTeX view, the
// file and the AI see the same LaTeX). Here it is inserted, numbered and edited: a
// click opens a box under it to type its LaTeX, the typeset result live above; the
// box's switch makes it numbered or not (equation / equation*).

import { Extension } from "@tiptap/core";
import { MathfieldElement } from "mathlive";
import { NodeSelection, Plugin, PluginKey, TextSelection } from "@tiptap/pm/state";
import { blockPlace, selectOnFocus } from "./figure.js";
import { showToast } from "./fields.js";
import { mathError, mathLines } from "./latex_render.js";
import { editSource, wholeInsertion } from "./source_changes.js";
import { NO_TRACK, newId } from "./track_edits.js";
import { equationKey, renameEquationKey } from "./xref.js";

import { tx } from "./text.js";
export { wholeInsertion };

// The display-maths environments an equation can be, and \[ \] / $$ (env "").
const ENVS = ["equation", "align", "gather", "multline", "flalign", "alignat", "eqnarray", "displaymath"];
const NUMBERED = ["equation", "align", "gather", "multline", "flalign", "alignat", "eqnarray"];

// No blank line inside: in maths it ends the paragraph, an error ("Missing $ inserted").
export const NEW_EQUATION = "\\begin{equation}\n\\end{equation}";

// The equation in a LaTeX block's source: its environment, whether starred, and where
// its body is (the text between \begin{…} and \end{…}); null when it isn't one.
export function equationOf(source) {
  const lead = source.length - source.trimStart().length;
  const text = source.trim();
  const env = /^\\begin\{([a-z]+)(\*?)\}(\{[^}]*\})?/.exec(text);
  if (env && ENVS.includes(env[1])) {
    const close = new RegExp(`\\\\end\\{${env[1]}\\*?\\}$`).exec(text);
    if (!close) return null;
    return { env: env[1], star: !!env[2], from: lead + env[0].length, to: lead + close.index };
  }
  const bare = /^(\\\[|\$\$)[\s\S]*(\\\]|\$\$)$/.exec(text);
  if (bare && (bare[1] === "\\[") === (bare[2] === "\\]")) return { env: "", star: true, from: lead + 2, to: lead + text.length - 2 };
  return null;
}

export const isEquation = (source) => !!equationOf(source || "");
export const isNumbered = (eq) => !!eq && !eq.star && NUMBERED.includes(eq.env);

// An equation with one number has its key in the box's own field (step 4a-2): its
// \label is kept out of the LaTeX there and put back at the end of its body.
const keyed = (eq) => eq?.env === "equation";
const LABELS = /\s*\\label\{[^}]*\}/g;

// The visual editor (step 4a-3): MathLive, offline. Its fonts are copied next to the
// bundle (vite.config.js); no sounds. Only one-line equations are edited visually;
// align and the like have lines and columns MathLive doesn't keep, so LaTeX there.
MathfieldElement.fontsDirectory = new URL("./mathlive/fonts/", import.meta.url).href;
MathfieldElement.soundsDirectory = null;
MathfieldElement.plonkSound = null;
MathfieldElement.keypressSound = null;
const visualFits = (source) => !!visualLinesOf(source);
const MODE_KEY = "sciribe.equationMode";
const savedMode = () => {
  try {
    return localStorage.getItem(MODE_KEY) === "latex" ? "latex" : "visual";
  } catch {
    return "visual";
  }
};

// Equations of several lines (step 4a-5): `align` (each line numbered), `equation` with
// `aligned` inside (one number), `align*` (none). The box shows their lines; the
// `aligned` around them is kept out of it.
const ALIGNED = /^\s*\\begin\{aligned\}([\s\S]*?)\\end\{aligned\}\s*$/;
const NO_NUMBER = /\s*\\(nonumber|notag)\b/g;
const inAligned = (eq, source) => eq?.env === "equation" && ALIGNED.test(source.slice(eq.from, eq.to).replace(LABELS, ""));

// "each", "one" or "none" for an equation of lines as the box makes them; null else.
export function lineKind(source) {
  const eq = equationOf(source || "");
  if (!eq) return null;
  if (eq.env === "align") return eq.star ? "none" : "each";
  if (inAligned(eq, source)) return eq.star ? "none" : "one";
  return null;
}

// Where in a line the first & and the first relation (=, <, \le…) are, outside braces
// and inner environments; -1 for none.
const RELATION = /^(=|<|>|\\(?:leq?|geq?|neq|ne|approx|equiv|simeq|sim|cong|propto|to|mapsto|Rightarrow|Leftarrow|Leftrightarrow|iff|ll|gg|subseteq|subset|supseteq|supset|in)(?![A-Za-z]))/;
function scanLine(line) {
  let depth = 0;
  let amp = -1;
  let rel = -1;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === "{") depth++;
    else if (ch === "}") depth--;
    else if (ch === "\\" && line.startsWith("\\begin{", i)) depth++;
    else if (ch === "\\" && line.startsWith("\\end{", i)) depth--;
    if (depth === 0) {
      if (ch === "&" && line[i - 1] !== "\\" && amp < 0) amp = i;
      if (rel < 0 && line[i - 1] !== "\\" && RELATION.test(line.slice(i))) rel = i;
    }
    if (ch === "\\") {
      // a command: its name is skipped (\& and \\ too)
      const name = /^\\([A-Za-z]+|.)/.exec(line.slice(i));
      if (name && !RELATION.test(line.slice(i))) i += name[0].length - 1;
    }
  }
  return { amp, rel };
}

// Each line with an & before its first relation when it has no &, so they line up.
export function alignLines(body) {
  return mathLines(body)
    .map((line) => {
      const { amp, rel } = scanLine(line);
      if (amp >= 0 || !line.trim()) return line;
      // No relation (a continued line, + c): it starts at the column.
      if (rel < 0) return line.replace(/^(\s*)/, "$1&");
      return `${line.slice(0, rel)}&${line.slice(rel)}`;
    })
    .join("\\\\");
}

const stripAmps = (line) => {
  let out = line;
  for (let { amp } = scanLine(out); amp >= 0; ({ amp } = scanLine(out))) out = out.slice(0, amp) + out.slice(amp + 1);
  return out;
};
const firstLabel = (text) => (text.match(LABELS) || [])[0]?.trim() || "";
const build = (env, lines, after = "") => `\\begin{${env}}\n${lines.map((l) => l.trim()).join(" \\\\\n")}\n${after}\\end{${env}}`;
const linesBody = (lines) => lines.map((l) => l.trim()).join(" \\\\\n");

// The lines of an equation of several lines, labels and all.
function linesOf(source) {
  const eq = equationOf(source);
  const body = source.slice(eq.from, eq.to);
  if (eq.env === "align") return { lines: mathLines(body), label: "" };
  return { lines: mathLines(ALIGNED.exec(body.replace(LABELS, ""))[1]), label: firstLabel(body) };
}

// An equation of lines made "each", "one" or "none". A label for one number goes on
// the first line and back (references keep pointing at the first number).
export function withLineKind(source, kind) {
  if (!lineKind(source) || lineKind(source) === kind) return source;
  const { lines, label } = linesOf(source);
  if (kind === "one") {
    const own = label || lines.map(firstLabel).find(Boolean) || "";
    const clean = lines.map((l) => l.replace(LABELS, "").replace(NO_NUMBER, ""));
    return `\\begin{equation}\n\\begin{aligned}\n${linesBody(clean)}\n\\end{aligned}${own ? ` ${own}` : ""}\n\\end{equation}`;
  }
  const out = lines.map((l) => l.replace(NO_NUMBER, ""));
  if (label && out.length && !out.some((l) => /\\label\{/.test(l))) out[0] = `${out[0].replace(/\s+$/, "")} ${label}`;
  return build(kind === "each" ? "align" : "align*", out);
}

// After an edit in the box: a line break (\\) makes a one-line equation `align` (or
// `align*` unnumbered); one line left makes it `equation` again (its & dropped).
export function normalizeLines(source) {
  const eq = equationOf(source || "");
  if (!eq) return source;
  const kind = lineKind(source);
  if (kind) {
    const { lines, label } = linesOf(source);
    if (lines.length > 1) return source;
    const line = stripAmps(lines[0] || "").replace(NO_NUMBER, "");
    const own = label || firstLabel(line);
    const text = line.replace(LABELS, "").trim();
    return kind === "none" ? build("equation*", [text]) : `\\begin{equation}\n${text}${own ? ` ${own}` : ""}\n\\end{equation}`;
  }
  if (!(eq.env === "equation" || eq.env === "displaymath" || !eq.env)) return source;
  const body = source.slice(eq.from, eq.to);
  const lines = mathLines(body.replace(LABELS, ""));
  if (lines.length < 2) return source;
  const out = [...lines];
  const label = firstLabel(body);
  if (label) out[0] = `${out[0].replace(/\s+$/, "")} ${label}`;
  return build(isNumbered(eq) ? "align" : "align*", out);
}

// The lines the visual editor shows (step 4a-6): each line's maths without its &, its
// \label and \nonumber kept aside; null when the equation can't be shown so (an &
// elsewhere than before the first relation or at the start, two, \intertext, \tag,
// an environment other than equation, align or aligned).
export function visualLinesOf(source) {
  const eq = equationOf(source || "");
  if (!eq) return null;
  const kind = lineKind(source);
  const single = !kind && (eq.env === "equation" || eq.env === "displaymath" || !eq.env);
  if (!kind && !single) return null;
  const lines = mathLines(bodyOf(source));
  if (single && lines.length > 1) return null;
  const out = [];
  for (const raw of lines) {
    if (/\\(intertext|shortintertext|tag)\b/.test(raw)) return null;
    const label = firstLabel(raw);
    const nonumber = /\\(nonumber|notag)\b/.test(raw);
    let math = raw.replace(LABELS, "").replace(NO_NUMBER, "").trim();
    const { amp } = scanLine(math);
    if (amp >= 0) {
      const without = math.slice(0, amp) + math.slice(amp + 1);
      const again = scanLine(without);
      if (again.amp >= 0 || !(again.rel === amp || (again.rel < 0 && amp === 0))) return null;
      math = without.trim();
    }
    out.push({ math, label, nonumber });
  }
  return out;
}

// A line's number turned off (\nonumber) or on again (step 4a-5): the k-th line that
// can have one (not one with its own \tag), as the drawing places them.
export function toggleLineNumber(source, k) {
  const eq = equationOf(source || "");
  if (!eq || eq.star || !["align", "gather", "flalign", "alignat"].includes(eq.env)) return null;
  const lines = mathLines(source.slice(eq.from, eq.to));
  const can = lines.map((l, i) => (i < lines.length - 1 || l.trim() !== "") && !/\\tag\b/.test(l));
  let seen = -1;
  const i = can.findIndex((c) => c && ++seen === k);
  if (i < 0) return null;
  const line = lines[i];
  const off = /\\(nonumber|notag)\b/.test(line);
  lines[i] = off ? line.replace(NO_NUMBER, "") : line.replace(/(\s*)$/, " \\nonumber$1");
  return source.slice(0, eq.from) + lines.join("\\\\") + source.slice(eq.to);
}

// The body as the box shows it (without the line breaks around it), and back.
export function bodyOf(source) {
  const eq = equationOf(source);
  if (!eq) return "";
  let body = source.slice(eq.from, eq.to);
  if (keyed(eq)) body = body.replace(LABELS, "");
  if (inAligned(eq, source)) body = ALIGNED.exec(body)[1];
  return body.replace(/^\n/, "").replace(/\s+$/, "");
}

export function withBody(source, body) {
  const eq = equationOf(source);
  if (!eq) return source;
  if (inAligned(eq, source)) body = `\\begin{aligned}\n${body}\n\\end{aligned}`;
  const labels = keyed(eq) ? (source.slice(eq.from, eq.to).match(LABELS) || []).map((l) => ` ${l.trim()}`).join("") : "";
  // Blank lines are left out (an error in maths); an empty body is no line at all.
  const lines = `${body}${labels}`.split("\n").filter((line) => line.trim());
  const text = lines.length ? `${lines.join("\n")}\n` : "";
  return `${source.slice(0, eq.from)}\n${text}${source.slice(eq.to)}`;
}

// Numbered or not: equation ↔ equation*, align ↔ align*…; \[ \] numbered becomes an
// equation, displaymath an equation*.
export function withNumbering(source, on) {
  const eq = equationOf(source);
  if (!eq || isNumbered(eq) === on) return source;
  const body = source.slice(eq.from, eq.to);
  if (!eq.env || eq.env === "displaymath") {
    return on ? `\\begin{equation}${body}\\end{equation}` : source;
  }
  const star = on ? "" : "*";
  const head = new RegExp(`\\\\begin\\{${eq.env}\\*?\\}`);
  const tail = new RegExp(`\\\\end\\{${eq.env}\\*?\\}(\\s*)$`);
  return source.slice(0, eq.from).replace(head, `\\begin{${eq.env}${star}}`) + body + source.slice(eq.to).replace(tail, `\\end{${eq.env}${star}}$1`);
}

function tracker(editor) {
  const t = editor.storage.trackEdits;
  return t?.on && t.author ? t.author : null;
}

// The block at `pos` given a new source: tracked when Track changes is on (a new
// equation stays new as a whole), its pending changes moved otherwise.
export function setEquationSource(editor, pos, next) {
  const node = editor.state.doc.nodeAt(pos);
  if (!node || node.type.name !== "latexBlock" || node.attrs.source === next) return;
  const author = tracker(editor);
  let changes;
  if (wholeInsertion(node.attrs)) {
    const { id, author: who } = node.attrs.changes[0];
    changes = [{ kind: "insertion", id, author: who, from: 0, to: next.length }];
  } else {
    ({ changes } = editSource(node.attrs.source, node.attrs.changes || [], next, author ? { author, id: newId() } : null));
  }
  const tr = editor.state.tr.setNodeMarkup(pos, null, { ...node.attrs, source: next, changes });
  editor.view.dispatch(tr.setMeta(NO_TRACK, true));
}

// Insert → Equation (Word view): a numbered equation at the cursor, in place of an
// empty paragraph or after the cursor's block, its box open. With Track changes on it
// is new as a whole.
export function insertEquation(editor) {
  const { state } = editor;
  const { $from, empty } = state.selection;
  const top = $from.depth >= 1 ? $from.node(1) : null;
  if (top?.type.name === "statement" && $from.depth >= 2) return insertInStatement(editor);
  const author = tracker(editor);
  const changes = author ? [{ kind: "insertion", id: newId(), author, from: 0, to: NEW_EQUATION.length }] : [];
  const node = state.schema.nodes.latexBlock.create({ source: NEW_EQUATION, changes });
  const tr = state.tr;
  let at;
  if (empty && top?.type.name === "paragraph" && !top.content.size) {
    at = $from.before(1);
    tr.replaceWith(at, at + top.nodeSize, node);
  } else {
    at = blockPlace(state.doc, $from.pos);
    tr.insert(at, node);
  }
  tr.setSelection(NodeSelection.create(tr.doc, at)).setMeta(NO_TRACK, true).scrollIntoView();
  editor.view.dispatch(tr);
  focusEquationBox(editor, at);
}

// In a statement (step 4b-1b): in place of an empty paragraph that isn't its first (its
// heading's), else after the cursor's paragraph or list; a paragraph after it when it
// is the statement's last, to go on writing.
function insertInStatement(editor) {
  const { state } = editor;
  const { $from, empty } = state.selection;
  const author = tracker(editor);
  const changes = author ? [{ kind: "insertion", id: newId(), author, from: 0, to: NEW_EQUATION.length }] : [];
  const node = state.schema.nodes.latexBlock.create({ source: NEW_EQUATION, changes });
  const inner = $from.node(2);
  const tr = state.tr;
  let at;
  if (empty && inner.type.name === "paragraph" && !inner.content.size && $from.index(1) > 0) {
    at = $from.before(2);
    tr.replaceWith(at, at + inner.nodeSize, node);
  } else {
    at = $from.after(2);
    tr.insert(at, node);
  }
  const end = tr.doc.resolve(at).end(1);
  if (at + node.nodeSize >= end) tr.insert(at + node.nodeSize, state.schema.nodes.paragraph.create());
  tr.setSelection(NodeSelection.create(tr.doc, at)).setMeta(NO_TRACK, true).scrollIntoView();
  editor.view.dispatch(tr);
  focusEquationBox(editor, at);
}

// The box of the equation at `pos`, focused (after Insert, or Enter on it); `typed`
// goes in at its end (a key pressed while the equation was selected).
export function focusEquationBox(editor, pos, typed = "") {
  const go = () => {
    const dom = editor.view.nodeDOM(pos);
    const field = dom?.querySelector?.(".sc-eq-visual-lines:not([hidden]) .sc-eq-visual");
    if (field) {
      field.focus();
      field.executeCommand("moveToMathfieldEnd");
      if (typed) field.insert(typed, { insertionMode: "replaceSelection", format: "latex" }) && field.dispatchEvent(new Event("input"));
      return;
    }
    const input = dom?.querySelector?.(".sc-eq-input");
    if (!input) return;
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
    if (typed) {
      input.value += typed;
      input.dispatchEvent(new Event("input", { bubbles: true }));
    }
  };
  // A timer, not an animation frame: WebKit holds frames back in a window behind others.
  if (typed) go();
  else setTimeout(go, 0);
}

// A selected equation (a click selects it, as a figure): Delete or Backspace removes
// it, Enter edits it in its box, and a typed character starts editing there.
export const EquationKeys = Extension.create({
  name: "equationKeys",
  addProseMirrorPlugins() {
    const editor = this.editor;
    return [
      new Plugin({
        key: new PluginKey("sciribeEquationKeys"),
        props: {
          handleKeyDown(view, event) {
            const sel = view.state.selection;
            if (!(sel instanceof NodeSelection) || sel.node.type.name !== "latexBlock") return false;
            // An algorithm (step 4c-1): Enter edits its steps.
            if (/^\s*\\begin\{(algorithm\*?|algorithm2e)\}/.test(sel.node.attrs.source)) {
              if (event.key !== "Enter" || event.metaKey || event.ctrlKey) return false;
              const dom = view.nodeDOM(sel.from);
              setTimeout(() => dom?.querySelector?.(".sc-alg-box")?.sciribeStepsField?.()?.focus(), 0);
              return true;
            }
            if (!isEquation(sel.node.attrs.source)) return false;
            if (event.key === "Enter" && !event.metaKey && !event.ctrlKey) {
              focusEquationBox(editor, sel.from);
              return true;
            }
            if (event.key.length === 1 && !event.metaKey && !event.ctrlKey && !event.altKey) {
              focusEquationBox(editor, sel.from, event.key);
              return true;
            }
            return false;
          },
        },
      }),
    ];
  },
});

// MathLive's maths keyboard, shown with its toggle in the visual field: away when that
// field is no longer where one types (the box closed, LaTeX chosen, a new line).
export function hideKeyboard() {
  const keyboard = window.mathVirtualKeyboard;
  if (keyboard?.visible) keyboard.hide({ animate: true });
}

// The box under an equation: its LaTeX, the numbered switch, why it can't be typeset.
// `getPos` and `editor` as the node view has them; returns { dom, show(node), open,
// close }.
export function equationBox(editor, getPos) {
  const box = document.createElement("div");
  box.className = "sc-eq-box";
  box.contentEditable = "false";
  const head = document.createElement("div");
  head.className = "sc-eq-head";
  const title = document.createElement("span");
  title.className = "sc-eq-title";
  title.textContent = "Equation";
  // Visual or LaTeX: one switch of two halves; the choice is remembered.
  const modes = document.createElement("span");
  modes.className = "sc-eq-modes";
  modes.setAttribute("role", "group");
  modes.setAttribute("aria-label", tx("editor.equations.edit_as"));
  const modeButton = (mode, label, tip) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "sc-eq-mode";
    b.dataset.mode = mode;
    b.textContent = label;
    b.title = tip;
    b.addEventListener("mousedown", (event) => event.preventDefault());
    b.addEventListener("click", () => setMode(mode, true));
    modes.append(b);
    return b;
  };
  const visualButton = modeButton("visual", tx("editor.equations.visual"), tx("editor.equations.edit_visually"));
  const latexButton = modeButton("latex", "LaTeX", tx("editor.equations.edit_latex"));
  const numbered = document.createElement("button");
  numbered.type = "button";
  numbered.className = "sc-eq-number";
  // The key cross-references use (step 4a-2), as a figure's: renaming it renames them.
  const keyBox = document.createElement("input");
  keyBox.className = "sc-fig-key sc-eq-key";
  keyBox.spellcheck = false;
  keyBox.placeholder = "key";
  keyBox.title = tx("editor.equations.key_title");
  keyBox.setAttribute("aria-label", tx("editor.equations.key_label"));
  const hint = document.createElement("span");
  hint.className = "sc-eq-hint";
  const hints = () => {
    hint.textContent = box.contains(document.activeElement) ? tx("editor.equations.hint_open") : tx("editor.equations.hint_closed");
  };
  hints();
  // With several lines (step 4a-5): each line numbered, one number, or none.
  const lineNums = document.createElement("span");
  lineNums.className = "sc-eq-modes sc-eq-lines";
  lineNums.setAttribute("role", "group");
  lineNums.setAttribute("aria-label", "Numbers");
  const lineButtons = [
    ["each", tx("editor.equations.each_line"), tx("editor.equations.each_line_title")],
    ["one", tx("editor.equations.one_number"), tx("editor.equations.one_number_title")],
    ["none", tx("editor.equations.none"), tx("editor.equations.none_title")],
  ].map(([kind, label, tip]) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "sc-eq-mode";
    b.dataset.kind = kind;
    b.textContent = label;
    b.title = tip;
    b.addEventListener("mousedown", (event) => event.preventDefault());
    b.addEventListener("click", () => {
      const at = pos();
      if (at === null || !current) return;
      const source = current.attrs.source;
      setEquationSource(editor, at, withLineKind(withBody(source, alignLines(bodyOf(source))), kind));
      editing().focus();
    });
    lineNums.append(b);
    return b;
  });
  head.append(title, modes, numbered, lineNums, keyBox, hint);
  const input = document.createElement("textarea");
  input.className = "sc-eq-input";
  input.spellcheck = false;
  input.rows = 2;
  input.setAttribute("aria-label", tx("editor.equations.latex_label"));
  input.placeholder = tx("editor.equations.type_latex_maths");
  const error = document.createElement("div");
  error.className = "sc-eq-error";
  // The visual editor (step 4a-3): a field per line (step 4a-6), each line's \label and
  // \nonumber kept aside (metas).
  const lineFields = document.createElement("div");
  lineFields.className = "sc-eq-visual-lines";
  let fields = [];
  let metas = [];
  box.append(head, input, lineFields, error);
  let current = null;
  let mode = savedMode();
  let syncing = false;
  const visual = () => mode === "visual" && !!current && visualFits(current.attrs.source);
  const editing = () => (visual() ? fields.find((f) => f === document.activeElement) || fields[0] : input);
  function setMode(next, focus) {
    const was = current ? editing() : null;
    mode = next;
    try {
      localStorage.setItem(MODE_KEY, next);
    } catch {
      // the choice just isn't remembered
    }
    if (current) show(current, true);
    if (next !== "visual") hideKeyboard();
    if (was && was !== editing()) was.blur(); // MathLive otherwise thinks it still has focus
    // Again after a moment: WebKit doesn't focus MathLive's field just as it is shown.
    if (focus) {
      editing().focus();
      setTimeout(() => editing().focus(), 30);
    }
  }

  const pos = () => {
    const p = getPos();
    return typeof p === "number" ? p : null;
  };
  const fit = () => {
    input.rows = Math.max(2, Math.min(12, input.value.split("\n").length));
  };
  input.addEventListener("input", () => {
    const at = pos();
    if (at === null || !current) return;
    fit();
    const typed = withBody(current.attrs.source, input.value);
    const next = normalizeLines(typed);
    setEquationSource(editor, at, next);
    // Back to one line: its & gone from the box too.
    if (next !== typed && !lineKind(next)) {
      const caret = input.selectionStart;
      const before = (input.value.slice(0, caret).match(/(?<!\\)&/g) || []).length;
      input.value = bodyOf(next);
      input.setSelectionRange(caret - before, caret - before);
      fit();
    }
  });
  // A new line (step 4a-5): \\ at the cursor, the lines above lined up at their first
  // relation (an & before it when they have none).
  const newLine = (before, after) => {
    const at = pos();
    if (at === null || !current) return;
    const head = alignLines(before.replace(/\s+$/, ""));
    hideKeyboard();
    // The LaTeX box has the focus first, so the redraw leaves its text as typed.
    input.hidden = false;
    input.focus();
    input.value = `${head} \\\\\n${after.replace(/^[ \t]+/, "")}`;
    const caret = head.length + 4;
    setEquationSource(editor, at, normalizeLines(withBody(current.attrs.source, input.value)));
    const place = () => {
      input.hidden = false;
      input.focus();
      input.setSelectionRange(caret, caret);
      fit();
    };
    place();
    setTimeout(place, 0);
  };
  input.addEventListener("keydown", (event) => {
    event.stopPropagation(); // the editor's shortcuts stay out of the box
    if (event.key === "Enter" && (event.shiftKey || event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      newLine(input.value.slice(0, input.selectionStart), input.value.slice(input.selectionEnd));
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      close(true);
    }
  });
  // The lines written back: each line's maths, with an & before its first relation
  // when there are several, and its \nonumber and \label.
  function writeFields() {
    const at = pos();
    if (at === null || !current) return;
    const multi = fields.length > 1;
    const body = fields
      .map((f, i) => {
        const m = metas[i] || {};
        const math = f.getValue("latex-unstyled").trim();
        return `${multi ? alignLines(math) : math}${m.nonumber ? " \\nonumber" : ""}${m.label ? ` ${m.label}` : ""}`;
      })
      .join(" \\\\\n");
    setEquationSource(editor, at, normalizeLines(withBody(current.attrs.source, body)));
  }
  const focusField = (f, end = true) => {
    f.focus();
    f.executeCommand(end ? "moveToMathfieldEnd" : "moveToMathfieldStart");
  };
  // MathLive moves the focus to a field 60 ms after it is asked to: keys typed in that
  // time (straight after Shift+Enter) are kept and typed into the new line then.
  let incoming = null;
  let typedAhead = [];
  function expect(next) {
    incoming = next;
    typedAhead = [];
    const flush = () => {
      if (incoming !== next) return;
      incoming = null;
      for (const key of typedAhead) next.executeCommand(["typedText", key]);
      typedAhead = [];
    };
    next.addEventListener("focus", () => setTimeout(flush, 0), { once: true });
    setTimeout(flush, 150);
  }
  // A line after `f`, the cursor in it (Shift, Cmd or Ctrl+Enter).
  function addLine(f) {
    const i = fields.indexOf(f);
    const next = makeField();
    fields.splice(i + 1, 0, next);
    metas.splice(i + 1, 0, {});
    f.after(next);
    writeFields();
    expect(next);
    focusField(next);
  }
  function removeLine(f) {
    const i = fields.indexOf(f);
    fields.splice(i, 1);
    metas.splice(i, 1);
    f.remove();
    writeFields();
    focusField(fields[Math.max(0, i - 1)], i > 0);
  }
  function makeField() {
    const f = new MathfieldElement();
    f.className = "sc-eq-visual";
    f.setAttribute("aria-label", "A line of the equation");
    f.mathVirtualKeyboardPolicy = "manual";
    f.smartFence = true;
    f.addEventListener("input", () => {
      if (syncing || !current) return;
      // Lines made in MathLive another way (its menu): \displaylines{a \\ b} as lines.
      const lines = /^\s*\\displaylines\{([\s\S]*)\}\s*$/.exec(f.getValue("latex-unstyled"));
      if (lines) {
        const parts = mathLines(lines[1]).map((l) => l.trim());
        syncing = true;
        f.setValue(parts[0] || "", { silenceNotifications: true });
        syncing = false;
        let last = f;
        for (const part of parts.slice(1)) {
          const next = makeField();
          const at = fields.indexOf(last) + 1;
          fields.splice(at, 0, next);
          metas.splice(at, 0, {});
          last.after(next);
          next.setValue(part, { silenceNotifications: true });
          last = next;
        }
        writeFields();
        focusField(last);
        return;
      }
      writeFields();
    });
    // Before MathLive has the key: its own Cmd+Enter would wrap the maths in
    // \displaylines, which nothing else reads.
    f.addEventListener(
      "keydown",
      (event) => {
        // Typed while the focus is on its way to a new line: for that line.
        if (incoming && incoming !== f) {
          event.preventDefault();
          event.stopPropagation();
          if (event.key.length === 1 && !event.metaKey && !event.ctrlKey) typedAhead.push(event.key);
          else if (event.key === "Backspace") typedAhead.pop();
          return;
        }
        if (event.key === "Enter" && (event.shiftKey || event.metaKey || event.ctrlKey)) {
          event.preventDefault();
          event.stopPropagation();
          addLine(f);
        } else if (event.key === "Backspace" && fields.length > 1 && !f.getValue("latex-unstyled").trim()) {
          event.preventDefault();
          event.stopPropagation();
          removeLine(f);
        }
      },
      true,
    );
    // After MathLive has had the key (its shortcuts: / for a fraction, alpha for α…).
    f.addEventListener("keydown", (event) => {
      event.stopPropagation();
      // Esc closes, as in the LaTeX box, unless MathLive is using it (its menu or a
      // suggestion list).
      if (event.key === "Escape" && !document.querySelector(".ui-menu-container, .ML__popover.is-visible")) {
        event.preventDefault();
        close(true);
      }
    });
    // Up and down (and left and right at its ends) go on to the line above or below.
    f.addEventListener("move-out", (event) => {
      const i = fields.indexOf(f);
      const dir = event.detail?.direction;
      if ((dir === "upward" || dir === "backward") && i > 0) {
        event.preventDefault();
        focusField(fields[i - 1], true);
      } else if ((dir === "downward" || dir === "forward") && i < fields.length - 1) {
        event.preventDefault();
        focusField(fields[i + 1], false);
      }
    });
    f.addEventListener("focus", hints);
    f.addEventListener("blur", leave);
    return f;
  }
  const leave = () => {
    hints();
    // Clicking the switch keeps it open; leaving the equation closes it. MathLive's
    // menu and keyboard sit outside the box and keep it open too.
    setTimeout(() => {
      const active = document.activeElement;
      if (box.contains(active) || active?.closest?.(".ui-menu-container, .ML__keyboard")) return;
      if (document.querySelector(".ui-menu-container")) return;
      const at = pos();
      const sel = editor.state.selection;
      if (!(sel instanceof NodeSelection && sel.from === at)) close(false);
    }, 0);
  };
  input.addEventListener("focus", hints);
  input.addEventListener("blur", leave);
  selectOnFocus(keyBox);
  const commitKey = () => {
    const at = pos();
    if (at === null || !current) return;
    const why = renameEquationKey(editor, at, keyBox.value);
    if (why) {
      showToast(why);
      keyBox.value = equationKey(current.attrs.source);
    }
  };
  keyBox.addEventListener("keydown", (event) => {
    event.stopPropagation();
    if (event.key === "Enter") {
      event.preventDefault();
      commitKey();
      editing().focus();
    } else if (event.key === "Escape") {
      event.preventDefault();
      keyBox.value = equationKey(current?.attrs.source);
      editing().focus();
    }
  });
  keyBox.addEventListener("blur", () => {
    if (current && keyBox.value.trim() !== equationKey(current.attrs.source)) commitKey();
    setTimeout(() => {
      if (box.contains(document.activeElement)) return;
      const sel = editor.state.selection;
      if (!(sel instanceof NodeSelection && sel.from === pos())) close(false);
    }, 0);
  });
  numbered.addEventListener("mousedown", (event) => event.preventDefault());
  numbered.addEventListener("click", () => {
    const at = pos();
    if (at === null || !current) return;
    const on = !isNumbered(equationOf(current.attrs.source));
    setEquationSource(editor, at, withNumbering(current.attrs.source, on));
    editing().focus();
  });

  function show(node, refill = false) {
    current = node;
    const eq = equationOf(node.attrs.source);
    const on = isNumbered(eq);
    numbered.classList.toggle("on", on);
    numbered.setAttribute("aria-pressed", String(on));
    numbered.textContent = on ? tx("editor.equations.numbered") : tx("editor.equations.not_numbered");
    numbered.title = on ? tx("editor.equations.click_unnumber") : tx("editor.equations.click_number");
    const kind = lineKind(node.attrs.source);
    numbered.hidden = !!kind;
    lineNums.hidden = !kind;
    for (const b of lineButtons) {
      b.classList.toggle("on", b.dataset.kind === kind);
      b.setAttribute("aria-pressed", String(b.dataset.kind === kind));
    }
    const vis = visualLinesOf(node.attrs.source);
    const fits = !!vis;
    // While its LaTeX is being typed, the box stays on it (lines back to one).
    const asVisual = visual() && !(document.activeElement === input && !input.hidden);
    input.hidden = asVisual;
    lineFields.hidden = !asVisual;
    visualButton.disabled = !fits;
    visualButton.title = fits
      ? tx("editor.equations.edit_visually")
      : tx("editor.equations.edited_in_latex");
    visualButton.classList.toggle("on", asVisual);
    latexButton.classList.toggle("on", !asVisual);
    visualButton.setAttribute("aria-pressed", String(asVisual));
    latexButton.setAttribute("aria-pressed", String(!asVisual));
    if (refill || document.activeElement !== input) {
      input.value = bodyOf(node.attrs.source);
      fit();
    }
    // A field per line: as many as it has lines (the one being typed in kept), each
    // showing its line unless it is being typed in.
    const shown = vis || [{ math: bodyOf(node.attrs.source) }];
    if (vis) metas = vis.map((v) => ({ label: v.label, nonumber: v.nonumber }));
    while (fields.length < shown.length) {
      const f = makeField();
      fields.push(f);
      lineFields.append(f);
    }
    for (let i = fields.length - 1; i >= shown.length; i--) {
      if (fields[i] === document.activeElement && !refill) continue;
      fields[i].remove();
      fields.splice(i, 1);
    }
    shown.forEach((line, i) => {
      const f = fields[i];
      if (!f || (!refill && f === document.activeElement)) return;
      if (f.getValue("latex-unstyled") !== line.math) {
        syncing = true;
        f.setValue(line.math, { silenceNotifications: true });
        syncing = false;
      }
    });
    keyBox.hidden = !(keyed(eq) && on);
    if (document.activeElement !== keyBox) keyBox.value = equationKey(node.attrs.source);
    const why = mathError(node.attrs.source);
    error.textContent = why ? tx("editor.equations.cant_typeset", { why }) : "";
  }
  function open() {
    box.classList.add("open");
    hints();
  }
  function close(toEditor) {
    box.classList.remove("open");
    hideKeyboard();
    // Lines typed since the last new line lined up too.
    const at0 = pos();
    if (at0 !== null && current && lineKind(current.attrs.source)) {
      const body = bodyOf(current.attrs.source);
      const lined = alignLines(body);
      if (lined !== body) setEquationSource(editor, at0, withBody(current.attrs.source, lined));
    }
    if (!toEditor) return;
    const at = pos();
    if (at === null) return;
    const { doc } = editor.state;
    const after = Math.min(at + doc.nodeAt(at).nodeSize, doc.content.size);
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.near(doc.resolve(after))));
    editor.view.focus();
  }
  return { dom: box, show, open, close };
}
