// The toolbar's formatting in the LaTeX view (PLAN.md §2.5): each control writes the
// LaTeX the Word view writes for it (core/latex/writer.py), so the result reads back
// the same. Selections that can't be changed safely are left alone, with a message.
import { showToast } from "./fields.js";

import { tx } from "./text.js";
// The commands the Word view writes for each mark; the others are also taken off.
export const MARK_COMMANDS = {
  bold: ["textbf"],
  italic: ["emph", "textit"],
  underline: ["uline", "underline"],
  strike: ["sout"],
  subscript: ["textsubscript"],
  superscript: ["textsuperscript"],
};
const MARK_NAMES = {
  bold: tx("editor.latex_format.bold"),
  italic: tx("editor.latex_format.italic"),
  underline: tx("editor.latex_format.underline"),
  strike: tx("editor.latex_format.strikethrough"),
  subscript: tx("editor.latex_format.subscript"),
  superscript: tx("editor.latex_format.superscript"),
};
// Text colour and highlight: \textcolor{scTextBlue}{…}, \schl{scHlYellow}{…}.
const COLOUR_COMMANDS = { text: "textcolor", highlight: "schl" };
const COLOUR_PREFIX = { text: "scText", highlight: "scHl" };
const COLOUR_NAMES = { text: tx("editor.latex_format.text_colour"), highlight: tx("editor.latex_format.highlight") };
const ALIGN_COMMANDS = { left: "scleft", center: "sccenter", right: "scright", justify: "scjustify" };
const SECTIONS = ["section", "subsection", "subsubsection"];
const HEADING = /^\\(section|subsection|subsubsection)(\*?)\{([\s\S]*)\}$/;
// What a paragraph can't hold if it is to become a heading, a list item or a quotation.
const NOT_TEXT = /\\(begin|end|item|title|author|maketitle|documentclass|section|subsection|subsubsection)\b/;
const LIST_ENVS = { bullet: "itemize", ordered: "enumerate" };
const FOLLOW_TEMPLATE = tx("editor.latex_format.headings_quotations_and_the_opening");

// ------------------------------------------------------------------ reading
// Where the paper's text is: between \begin{document} and \end{document}.
function body(doc) {
  const begin = doc.indexOf("\\begin{document}");
  const end = doc.lastIndexOf("\\end{document}");
  return {
    from: begin < 0 ? 0 : begin + "\\begin{document}".length,
    to: end < 0 ? doc.length : end,
  };
}

// Is the character at i escaped (an odd number of backslashes before it)?
function escaped(doc, i) {
  let slashes = 0;
  while (i - slashes > 0 && doc[i - slashes - 1] === "\\") slashes++;
  return slashes % 2 === 1;
}

// Does pos sit inside a command's name, or right after one (\textbf|)?
function inCommandName(doc, pos) {
  let i = pos;
  while (i > 0 && /[A-Za-z@]/.test(doc[i - 1])) i--;
  return i > 0 && doc[i - 1] === "\\" && !escaped(doc, i - 1);
}

// Braces balanced and never closing more than they open; comments and \{ skipped.
function balanced(text) {
  let depth = 0;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === "\\") i++;
    else if (c === "%") {
      while (i < text.length && text[i] !== "\n") i++;
    } else if (c === "{") depth++;
    else if (c === "}" && --depth < 0) return false;
  }
  return depth === 0;
}

// The position of the `}` that closes the `{` at `open`, or -1.
function closing(doc, open) {
  let depth = 0;
  for (let i = open; i < doc.length; i++) {
    const c = doc[i];
    if (c === "\\") i++;
    else if (c === "{") depth++;
    else if (c === "}" && --depth === 0) return i;
  }
  return -1;
}

const BLANK = /\n[ \t]*\n/g;

// Where the paragraph holding pos starts: after the last blank line before it.
function paragraphStart(doc, pos, lower) {
  let start = lower;
  for (const m of doc.slice(lower, pos).matchAll(BLANK)) start = lower + m.index + m[0].length;
  return start;
}

// Where it ends: at the next blank line, or `upper`.
function paragraphEnd(doc, pos, upper) {
  const m = new RegExp(BLANK.source).exec(doc.slice(pos, upper));
  return m ? pos + m.index : upper;
}

function trimmed(doc, from, to) {
  while (from < to && /\s/.test(doc[from])) from++;
  while (to > from && /\s/.test(doc[to - 1])) to--;
  return { from, to };
}

// The paragraphs the selection touches, trimmed, in order (empty ones left out).
function paragraphsIn(doc, from, to, range) {
  const start = paragraphStart(doc, from, range.from);
  const end = paragraphEnd(doc, Math.max(to, from), range.to);
  const out = [];
  let at = start;
  for (const m of doc.slice(start, end).matchAll(BLANK)) {
    out.push(trimmed(doc, at, start + m.index));
    at = start + m.index + m[0].length;
  }
  out.push(trimmed(doc, at, end));
  return out.filter((p) => p.to > p.from);
}

// The groups around pos in its paragraph, innermost first: { name, arg, start, open,
// close }. name is the command before the `{` ("" for a bare group) and arg its
// first argument when it has two (\textcolor{scTextBlue}{…}).
function groupsAround(doc, pos, lower) {
  const out = [];
  const stop = paragraphStart(doc, pos, lower);
  let depth = 0;
  for (let i = pos - 1; i >= stop; i--) {
    const c = doc[i];
    if ((c !== "{" && c !== "}") || escaped(doc, i)) continue;
    if (c === "}") depth++;
    else if (depth > 0) depth--;
    else {
      const before = doc.slice(Math.max(stop, i - 60), i);
      const match = /\\([A-Za-z]+)(?:\{([^{}]*)\})?$/.exec(before);
      const close = closing(doc, i);
      if (close < 0) break;
      out.push({
        name: match ? match[1] : "",
        arg: match ? match[2] : undefined,
        start: match ? i - match[0].length : i,
        open: i,
        close,
      });
    }
  }
  return out;
}

// The innermost environment around pos whose name is in `names`:
// { name, begin (start of \begin), bodyFrom, bodyTo, end (after \end{…}) }.
function environmentAround(doc, pos, names, range) {
  const pattern = new RegExp(`\\\\(begin|end)\\{(${names.join("|")})\\}`, "g");
  const tokens = [...doc.slice(range.from, range.to).matchAll(pattern)].map((m) => ({
    kind: m[1],
    name: m[2],
    from: range.from + m.index,
    to: range.from + m.index + m[0].length,
  }));
  const stack = [];
  let found = null;
  for (const t of tokens) {
    if (t.kind === "begin") stack.push(t);
    else {
      const open = stack.pop();
      if (open && open.from <= pos && pos <= t.to) {
        const inner = { name: open.name, begin: open.from, bodyFrom: open.to, bodyTo: t.from, end: t.to };
        if (!found || inner.begin > found.begin) found = inner;
      }
    }
  }
  return found;
}

function refuse(text) {
  showToast(text);
  return false;
}

function dispatch(view, changes, selection) {
  view.dispatch({ changes, selection, scrollIntoView: true });
  return true;
}

// ------------------------------------------------------- inline commands
// Wrap the selection in a command, change it, or take it off. opts: names (the
// command and the others that mean the same), what (for messages), arg (the first
// argument of a two-argument command), mode: "toggle" (a mark), "set" (a colour)
// or "remove" (no colour).
function wrapCommand(view, { names, what, arg, mode }) {
  const command = names[0];
  const open = (a) => (a === undefined ? `\\${command}{` : `\\${command}{${a}}{`);
  const state = view.state;
  const doc = state.doc.toString();
  const range = body(doc);
  const sel = state.selection.main;
  const { from, to } = sel.empty ? sel : trimmed(doc, sel.from, sel.to);
  if (from < range.from || to > range.to) {
    return refuse(`${what} works in the paper's text, after \\begin{document}.`);
  }
  if (inCommandName(doc, from) || (to > from && inCommandName(doc, to))) {
    return refuse(tx("editor.latex_format.can_t_start_or_end", { what }));
  }
  const text = doc.slice(from, to);
  const wrap = (part) => (mode === "set" ? `${open(arg)}${part}}` : part);
  // The selection is the whole command: \textbf{…}
  const two = arg !== undefined || mode === "remove";
  const whole = new RegExp(`^\\\\(${names.join("|")})${two ? "\\{[^{}]*\\}" : ""}\\{([\\s\\S]*)\\}$`).exec(text);
  if (whole && balanced(whole[2])) {
    const insert = wrap(whole[2]);
    const start = from + insert.indexOf(whole[2]);
    return dispatch(view, { from, to, insert }, { anchor: start, head: start + whole[2].length });
  }
  // Inside the command: change the selection (all of it if nothing is selected),
  // keeping the command on the text before and after, as the Word view does.
  const group = groupsAround(doc, from, range.from).find(
    (g) => names.includes(g.name) && (two ? g.arg !== undefined : g.arg === undefined),
  );
  if (group && to <= group.close) {
    const inner = { from: group.open + 1, to: group.close };
    const part = sel.empty ? inner : { from, to };
    const before = doc.slice(inner.from, part.from);
    const middle = doc.slice(part.from, part.to);
    const after = doc.slice(part.to, inner.to);
    if (!balanced(before) || !balanced(middle) || !balanced(after)) {
      return refuse(tx("editor.latex_format.can_t_change_part_of", { what }));
    }
    const again = (s) => (s.trim() ? `\\${group.name}${group.arg !== undefined ? `{${group.arg}}` : ""}{${s}}` : s);
    const head = again(before);
    const changed = wrap(middle);
    const insert = head + changed + again(after);
    const start = group.start + head.length + changed.indexOf(middle);
    return dispatch(view, { from: group.start, to: group.close + 1, insert }, { anchor: start, head: start + middle.length });
  }
  if (mode === "remove") return true; // nothing to take off
  if (sel.empty) {
    const insert = `${open(arg)}}`;
    return dispatch(view, { from, insert }, { anchor: from + insert.length - 1 });
  }
  if (new RegExp(BLANK.source).test(text)) {
    return refuse(tx("editor.latex_format.one_paragraph", { what }));
  }
  if (/\\(begin|end)\{/.test(text)) {
    return refuse(`${what} can't go around an environment (\\begin … \\end).`);
  }
  if (!balanced(text)) {
    return refuse(tx("editor.latex_format.matching_braces", { what }));
  }
  // Soul's highlight can't hold a strike (the Word view writes \schlst for it).
  if (command === "schl" && /\\sout\{/.test(text)) {
    return refuse(tx("editor.latex_format.highlight_around_strike"));
  }
  // In a highlight (soul) \uline fails; the Word view writes \underline there.
  const inside = command === "schl" ? text.replace(/\\uline\{/g, "\\underline{") : text;
  const opening = open(arg);
  return dispatch(
    view,
    { from, to, insert: `${opening}${inside}}` },
    { anchor: from + opening.length, head: from + opening.length + inside.length },
  );
}

// B, I, U, x₂, x²: wrap the selection in the mark's command, or take it off.
export function toggleLatexMark(view, mark) {
  const names = MARK_COMMANDS[mark];
  if (!names) return false;
  if (mark === "strike") {
    const doc = view.state.doc.toString();
    const from = view.state.selection.main.from;
    if (groupsAround(doc, from, body(doc).from).some((g) => g.name === "schl")) {
      return refuse(tx("editor.latex_format.strike_inside_highlight"));
    }
  }
  return wrapCommand(view, { names, what: MARK_NAMES[mark], mode: "toggle" });
}

// Text colour or highlight: name from the palette, or null to take it off.
export function setLatexColour(view, kind, name) {
  const command = COLOUR_COMMANDS[kind];
  if (!command) return false;
  const what = COLOUR_NAMES[kind];
  if (!name) return wrapCommand(view, { names: [command], what, mode: "remove" });
  const arg = COLOUR_PREFIX[kind] + name.charAt(0).toUpperCase() + name.slice(1);
  return wrapCommand(view, { names: [command], what, arg, mode: "set" });
}

// ------------------------------------------------------------ paragraphs
// Normal text (0) or Heading 1–3: the paragraph at the cursor becomes \section{…},
// \subsection{…}, \subsubsection{…}, or loses its heading command. The current
// heading's button again makes it normal text.
export function setLatexHeading(view, level) {
  const state = view.state;
  const doc = state.doc.toString();
  const range = body(doc);
  const pos = state.selection.main.head;
  if (pos < range.from || pos > range.to) {
    return refuse(tx("editor.latex_format.headings_in_text"));
  }
  const from = Math.max(paragraphStart(doc, pos, range.from), range.from);
  const p = trimmed(doc, from, paragraphEnd(doc, pos, range.to));
  const text = doc.slice(p.from, p.to);
  const heading = HEADING.exec(text);
  if (heading && balanced(heading[3])) {
    const current = SECTIONS.indexOf(heading[1]) + 1;
    const target = current === level ? 0 : level;
    const inner = heading[3];
    const insert = target ? `\\${SECTIONS[target - 1]}${heading[2]}{${inner}}` : inner;
    const start = target ? p.from + insert.length - 1 - inner.length : p.from;
    return dispatch(view, { from: p.from, to: p.to, insert }, { anchor: start + inner.length });
  }
  if (!level) return true; // already normal text
  const name = SECTIONS[level - 1];
  if (!text.trim()) {
    const insert = `\\${name}{}`;
    return dispatch(view, { from: pos, insert }, { anchor: pos + insert.length - 1 });
  }
  if (NOT_TEXT.test(text) || !balanced(text)) {
    return refuse(tx("editor.latex_format.only_paragraph_heading"));
  }
  const insert = `\\${name}{${text.replace(/\s*\n\s*/g, " ")}}`;
  return dispatch(view, { from: p.from, to: p.to, insert }, { anchor: p.from + insert.length - 1 });
}

// The selected paragraphs of text (or the one at the cursor), joined onto one line
// each; null, after a message, when one can't be used. `what` names the control.
function textParagraphs(view, what) {
  const state = view.state;
  const doc = state.doc.toString();
  const range = body(doc);
  const { from, to } = state.selection.main;
  if (from < range.from || to > range.to) {
    refuse(`${what} works in the paper's text, after \\begin{document}.`);
    return null;
  }
  const paragraphs = paragraphsIn(doc, from, to, range);
  for (const p of paragraphs) {
    const text = doc.slice(p.from, p.to);
    if (NOT_TEXT.test(text) || !balanced(text)) {
      refuse(tx("editor.latex_format.paragraphs_only", { what }));
      return null;
    }
  }
  return { doc, range, paragraphs, texts: paragraphs.map((p) => doc.slice(p.from, p.to).replace(/\s*\n\s*/g, " ")) };
}

// Bulleted or numbered list: the paragraphs become items of itemize / enumerate; in a
// list of the other kind it changes kind; in one of this kind, its items become
// paragraphs again.
export function toggleLatexList(view, kind) {
  const env = LIST_ENVS[kind];
  const what = kind === "ordered" ? tx("editor.latex_format.numbered_list") : tx("editor.latex_format.bulleted_list");
  const state = view.state;
  const doc = state.doc.toString();
  const range = body(doc);
  const pos = state.selection.main.head;
  const list = pos >= range.from && pos <= range.to ? environmentAround(doc, pos, Object.values(LIST_ENVS), range) : null;
  if (list) {
    if (list.name !== env) {
      return dispatch(view, [
        { from: list.begin, to: list.bodyFrom, insert: `\\begin{${env}}` },
        { from: list.bodyTo, to: list.end, insert: `\\end{${env}}` },
      ]);
    }
    const inner = doc.slice(list.bodyFrom, list.bodyTo);
    if (/\\begin\{/.test(inner)) {
      return refuse(tx("editor.latex_format.list_inside", { what }));
    }
    const items = inner
      .split(/\\item\b/)
      .slice(1)
      .map((s) => s.trim().replace(/\s*\n\s*/g, " "));
    const insert = items.join("\n\n");
    return dispatch(view, { from: list.begin, to: list.end, insert }, { anchor: list.begin });
  }
  const found = textParagraphs(view, what);
  if (!found) return false;
  const { paragraphs, texts } = found;
  if (!paragraphs.length) {
    const open = `\\begin{${env}}\n\\item `;
    return dispatch(view, { from: pos, insert: `${open}\n\\end{${env}}` }, { anchor: pos + open.length });
  }
  const insert = `\\begin{${env}}\n${texts.map((t) => `\\item ${t}`).join("\n")}\n\\end{${env}}`;
  const from = paragraphs[0].from;
  return dispatch(view, { from, to: paragraphs.at(-1).to, insert }, { anchor: from + insert.length });
}

// Quotation: the paragraphs go in a quote environment; inside one, they come out.
export function toggleLatexQuotation(view) {
  const state = view.state;
  const doc = state.doc.toString();
  const range = body(doc);
  const pos = state.selection.main.head;
  const quote = pos >= range.from && pos <= range.to ? environmentAround(doc, pos, ["quote", "quotation"], range) : null;
  if (quote) {
    const inner = doc.slice(quote.bodyFrom, quote.bodyTo).trim();
    return dispatch(view, { from: quote.begin, to: quote.end, insert: inner }, { anchor: quote.begin });
  }
  const found = textParagraphs(view, "Quotation");
  if (!found) return false;
  const { paragraphs, texts } = found;
  if (!paragraphs.length) {
    const open = "\\begin{quote}\n";
    return dispatch(view, { from: pos, insert: `${open}\n\\end{quote}` }, { anchor: pos + open.length });
  }
  const insert = `\\begin{quote}\n${texts.join("\n\n")}\n\\end{quote}`;
  const from = paragraphs[0].from;
  return dispatch(view, { from, to: paragraphs.at(-1).to, insert }, { anchor: from + insert.length });
}

// Align: the paragraphs (and lists) go in \scleft{…} … \scjustify{…}; null takes the
// alignment off, so the template's applies. Headings, quotations and the opening
// fields follow the template.
export function setLatexAlign(view, value) {
  const command = value ? ALIGN_COMMANDS[value] : null;
  const names = Object.values(ALIGN_COMMANDS);
  const state = view.state;
  const doc = state.doc.toString();
  const range = body(doc);
  const { from, to } = state.selection.main;
  if (from < range.from || to > range.to) {
    return refuse(tx("editor.latex_format.alignment_in_text"));
  }
  const changes = [];
  let template = false;
  for (const p of paragraphsIn(doc, from, to, range)) {
    let text = doc.slice(p.from, p.to);
    const wrapped = new RegExp(`^\\\\(${names.join("|")})\\{([\\s\\S]*)\\}$`).exec(text);
    if (wrapped && balanced(wrapped[2])) text = wrapped[2].replace(/^\n|\n$/g, "");
    const isList = /^\\begin\{(itemize|enumerate)\}[\s\S]*\\end\{(itemize|enumerate)\}$/.test(text.trim());
    if (!isList && (NOT_TEXT.test(text) || !balanced(text))) {
      template = true;
      continue;
    }
    const insert = command ? (isList ? `\\${command}{\n${text}\n}` : `\\${command}{${text}}`) : text;
    if (insert !== doc.slice(p.from, p.to)) changes.push({ from: p.from, to: p.to, insert });
  }
  if (!changes.length) return template ? refuse(FOLLOW_TEMPLATE) : true;
  return dispatch(view, changes);
}
