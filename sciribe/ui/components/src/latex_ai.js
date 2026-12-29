// AI actions in the LaTeX view (PLAN.md §2.4, Phase 3 step 10b): the same toolbar over
// selected LaTeX, Ask (⌘J) at a selection or the cursor, and the result as a tracked
// change in the LaTeX view itself (latex_changes.js). This mirrors pending.js, which
// does the same for the Word view, so Python runs one code path for both views.
//
// The paper's context (title, abstract, outline, the section around the selection)
// and its sections are read from the LaTeX itself.
//
// CM is NiceGUI's CodeMirror module (the same copy as the editor's).

import { isLatexBlockOnly } from "./ai_blocks.js";
import { BLOCK_REFUSED } from "./pending.js";
import { logEntry } from "./ref_log.js";

import { tx } from "./text.js";
const AI_PARTS = { body: true, abstract: true };
const PART_NAMES = { title: "title", authors: "authors", keywords: "keywords", preamble: "preamble" };
const HEADING = /\\(section|subsection|subsubsection)\*?\s*\{/g;
const LEVELS = { section: 1, subsection: 2, subsubsection: 3 };

// The end of the group whose "{" is at `open` (the index after its "}").
function groupEnd(text, open) {
  let depth = 0;
  for (let i = open; i < text.length; i++) {
    const ch = text[i];
    if (ch === "\\") {
      i++;
      continue;
    }
    if (ch === "{") depth++;
    else if (ch === "}" && --depth === 0) return i + 1;
  }
  return text.length;
}

// Where each part of the paper is in the LaTeX: the preamble, the opening fields and
// the body, as [{ part, from, to }]; the body is what no other part takes.
function partsOf(text) {
  const begin = text.indexOf("\\begin{document}");
  const bodyFrom = begin < 0 ? 0 : begin + "\\begin{document}".length;
  const endAt = text.lastIndexOf("\\end{document}");
  const bodyTo = endAt < 0 ? text.length : endAt;
  const parts = [{ part: "preamble", from: 0, to: bodyFrom }];
  const body = text.slice(bodyFrom, bodyTo);
  const add = (part, from, to) => parts.push({ part, from: bodyFrom + from, to: bodyFrom + to });
  for (const [command, part] of [
    ["\\title", "title"],
    ["\\author", "authors"],
  ]) {
    const re = new RegExp(`\\${command}\\s*(\\[[^\\]]*\\])?\\s*\\{`, "g");
    let m;
    while ((m = re.exec(body))) add(part, m.index, groupEnd(body, m.index + m[0].length - 1));
  }
  for (const [env, part] of [
    ["abstract", "abstract"],
    ["[A-Za-z]*keywords", "keywords"],
  ]) {
    const re = new RegExp(`\\\\begin\\{(${env})\\}([\\s\\S]*?)\\\\end\\{\\1\\}`, "g");
    let m;
    while ((m = re.exec(body))) {
      const inner = m.index + m[0].indexOf("}") + 1;
      add(part, inner, m.index + m[0].length - `\\end{${m[1]}}`.length);
    }
  }
  parts.push({ part: "end", from: bodyTo, to: text.length });
  return parts;
}

function partAt(parts, pos, end = false) {
  const hit = parts.find((p) => (end ? pos > p.from && pos <= p.to : pos >= p.from && pos < p.to));
  if (!hit) return "body";
  return hit.part === "end" ? "preamble" : hit.part;
}

// The headings of the body: { level, title, from (of the command), to (after it) }.
function headingsOf(text, parts) {
  const body = parts.find((p) => p.part === "preamble").to;
  const out = [];
  HEADING.lastIndex = body;
  let m;
  while ((m = HEADING.exec(text))) {
    const open = m.index + m[0].length - 1;
    const to = groupEnd(text, open);
    out.push({ level: LEVELS[m[1]], title: text.slice(open + 1, to - 1).trim(), from: m.index, to });
  }
  return out;
}

const inner = (parts, text, name) => {
  const p = parts.find((x) => x.part === name);
  return p ? text.slice(p.from, p.to).trim() : "";
};

// What the AI is told besides the selection (core/ai/context.py), from the LaTeX.
function paperContext(text, from, to, part) {
  const parts = partsOf(text);
  const headings = headingsOf(text, parts);
  const title = inner(parts, text, "title");
  const abstract = inner(parts, text, "abstract");
  const outline = headings.map((h) => ({ level: h.level, text: h.title }));
  let heading = "";
  let before = "";
  let after = "";
  if (part === "body") {
    const own = [...headings].reverse().find((h) => h.to <= from);
    const bodyEnd = parts.find((p) => p.part === "end").from;
    const opening = Math.max(...parts.filter((p) => ["title", "authors", "abstract", "keywords"].includes(p.part)).map((p) => p.to), parts[0].to);
    const sectionFrom = own ? own.to : opening;
    const next = headings.find((h) => h.from >= to && (!own || h.level <= own.level));
    const sectionTo = next ? next.from : bodyEnd;
    heading = own?.title || "";
    if (from > sectionFrom) before = text.slice(sectionFrom, from).trim();
    if (sectionTo > to) after = text.slice(to, sectionTo).trim();
  }
  return { part, title, abstract, outline, heading, before, after };
}

// Every heading's section (for Ask, which may name one).
function paperSections(text) {
  const parts = partsOf(text);
  const headings = headingsOf(text, parts);
  const bodyEnd = parts.find((p) => p.part === "end").from;
  return headings.map((h, i) => {
    const next = headings.slice(i + 1).find((x) => x.level <= h.level);
    return { level: h.level, heading: h.title, text: text.slice(h.to, next ? next.from : bodyEnd).trim() };
  });
}

export function attachLatexAI(view, CM, changes) {
  const pendingEffect = CM.StateEffect.define(); // { add: { id, from, to, point } } | { remove: id }
  const pendingField = CM.StateField.define({
    create: () => new Map(),
    update(value, tr) {
      let next = value;
      if (tr.docChanged) {
        next = new Map();
        for (const [id, r] of value) {
          const from = tr.changes.mapPos(r.from, r.point ? -1 : 1);
          const to = r.point ? from : tr.changes.mapPos(r.to, -1);
          if (r.point || to > from) next.set(id, { ...r, from, to });
        }
      }
      for (const e of tr.effects) {
        if (!e.is(pendingEffect)) continue;
        if (next === value) next = new Map(value);
        if (e.value.add) next.set(e.value.add.id, e.value.add);
        if (e.value.remove) next.delete(e.value.remove);
      }
      return next;
    },
    provide: (f) =>
      CM.EditorView.decorations.from(f, (ranges) =>
        CM.Decoration.set(
          [...ranges.values()]
            .filter((r) => r.to > r.from)
            .map((r) => CM.Decoration.mark({ class: "sc-pending" }).range(r.from, r.to)),
          true,
        ),
      ),
  });
  const listeners = [];
  const updates = CM.EditorView.updateListener.of((u) => {
    if (u.selectionSet || u.focusChanged || u.docChanged || u.viewportChanged) for (const f of listeners) f(u);
  });
  view.dispatch({ effects: CM.StateEffect.appendConfig.of([pendingField, updates]) });

  const doc = () => view.state.doc.toString();
  const mark = (add) =>
    view.dispatch({ effects: pendingEffect.of({ add }), annotations: CM.Transaction.addToHistory.of(false) });
  const unmark = (id) =>
    view.dispatch({ effects: pendingEffect.of({ remove: id }), annotations: CM.Transaction.addToHistory.of(false) });

  // Without a selection (Find citations at the cursor, step 8b): the paragraph holding
  // the cursor (between blank lines, inside its part of the paper), with where the
  // cursor is in it; or why it can't be used.
  function readCursorParagraph() {
    const { head, empty } = view.state.selection.main;
    if (!empty) return null;
    const text = doc();
    const parts = partsOf(text);
    const part = partAt(parts, head);
    if (!AI_PARTS[part]) return { refused: tx("editor.latex_ai.this_works_on_the_paper", { value: PART_NAMES[part] || part }) };
    const hit = parts.find((p) => p.part === part && head >= p.from && head <= p.to);
    let lo = hit ? hit.from : parts.find((p) => p.part === "preamble").to;
    let hi = hit ? hit.to : parts.find((p) => p.part === "end").from;
    const blank = /\n[ \t]*\n/g;
    let m;
    while ((m = blank.exec(text))) {
      const a = m.index;
      const b = m.index + m[0].length;
      if (b <= head && b > lo) lo = b;
      if (a >= head && a < hi) hi = a;
    }
    const para = text.slice(lo, hi);
    if (!para.trim()) return null;
    return { text: para, offset: head - lo, from: lo, to: hi };
  }

  // The selection and its context, or why it can't be used; null without a selection.
  function readSelection() {
    const { from, to, empty } = view.state.selection.main;
    if (empty) return null;
    const text = doc();
    const parts = partsOf(text);
    const first = partAt(parts, from);
    const last = partAt(parts, to, true);
    if (first !== last) return { refused: tx("editor.latex_ai.select_text_in_one_part") };
    if (!AI_PARTS[first]) return { refused: tx("editor.latex_ai.this_works_on_the_paper", { value: PART_NAMES[first] || first }) };
    const selected = text.slice(from, to);
    if (!selected.trim()) return null;
    return { text: selected, from, to, context: paperContext(text, from, to, first), blockOnly: isLatexBlockOnly(selected) };
  }

  // Ask's new text kept apart from what is around it, inside the change (so Reject
  // takes it too): new paragraphs and environments (a theorem, an algorithm) by blank
  // lines, a sentence by spaces.
  const spaced = (range, paragraphs) => {
    let text = paragraphs.join("\n\n");
    if (!text) return "";
    const before = view.state.sliceDoc(Math.max(0, range.from - 2), range.from);
    const after = view.state.sliceDoc(range.from, range.from + 2);
    if (paragraphs.length > 1 || /\n[ \t]*\n|^\s*\\begin\{/.test(text)) {
      if (before && !before.endsWith("\n\n")) text = (before.endsWith("\n") ? "\n" : "\n\n") + text;
      if (after && !after.startsWith("\n\n")) text += after.startsWith("\n") ? "\n" : "\n\n";
    } else {
      if (before && !/\s$/.test(before)) text = " " + text;
      if (after && !/^[\s.,;:!?)]/.test(after)) text += " ";
    }
    return text;
  };

  const api = {
    readSelection,
    readCursorParagraph,
    has: (id) => view.state.field(pendingField).has(id),
    // `block`: Fix with AI (Phase 9 step 9d) works on a block alone; the other actions
    // that change text don't (step 6a-1b).
    beginPending(id, block = false) {
      const selection = readSelection();
      if (!selection || selection.refused) return selection;
      if (selection.blockOnly && !block) return { refused: BLOCK_REFUSED }; // a block alone (step 6a-1b)
      mark({ id, from: selection.from, to: selection.to, point: false });
      return { id, text: selection.text, context: selection.context };
    },
    beginAsk(id) {
      const { from, to, empty } = view.state.selection.main;
      const text = doc();
      if (empty || !text.slice(from, to).trim()) {
        const part = partAt(partsOf(text), from);
        if (part !== "body") return { refused: tx("editor.latex_ai.ask_at_the_cursor_works", { value: PART_NAMES[part] || part }) };
        mark({ id, from, to: from, point: true });
        return { id };
      }
      const selection = readSelection();
      if (!selection || selection.refused) return selection || { refused: tx("editor.latex_ai.select_some_text_or_place") };
      mark({ id, from: selection.from, to: selection.to, point: false });
      return { id };
    },
    askData(id) {
      const range = view.state.field(pendingField).get(id);
      if (!range) return null;
      const text = doc();
      const part = range.point ? "body" : partAt(partsOf(text), range.from);
      const selected = range.point ? "" : text.slice(range.from, range.to);
      return { id, text: selected, context: paperContext(text, range.from, range.to, part), sections: paperSections(text), blockOnly: isLatexBlockOnly(selected) };
    },
    pendingRange: (id) => view.state.field(pendingField).get(id) || null,
    cancelPending: (id) => unmark(id),
    // Ask handing its request to Find citations or Refine & cite (step 8c-2c
    // increment 5): the marked text selected again (the cursor, without one).
    selectPending(id) {
      const range = view.state.field(pendingField).get(id);
      if (!range) return false;
      unmark(id);
      view.dispatch({ selection: { anchor: range.from, head: range.point ? range.from : range.to } });
      view.focus();
      return true;
    },
    // segments: [["equal"|"delete"|"insert", text], ...] turning the range's text into
    // the AI's (core/document/diff.py); an insertion may name its own change id as a
    // third item (a citation of Refine & cite's, step 8c-2). False when the text
    // changed meanwhile.
    // `comment`: an AI comment on the changed text in the same step ({id, text, lines}:
    // Refine & cite's papers, step 8c-2).
    applyPending(id, segments, changeId, author, comment = null) {
      const range = view.state.field(pendingField).get(id);
      if (!range) return false;
      const original = segments.filter(([op]) => op !== "insert").map(([, t]) => t).join("");
      if (view.state.sliceDoc(range.from, range.to) !== original) {
        unmark(id);
        return false;
      }
      const edits = [];
      const items = [];
      const deleted = {};
      let at = range.from; // in the text as it was
      let shift = 0; // how far the new text has moved from it
      let n = 0;
      const authors = { [changeId]: author };
      for (const [op, text, own] of segments) {
        if (own) authors[own] = author;
        if (op === "equal") {
          at += text.length;
        } else if (op === "delete") {
          const key = `${changeId}.${n++}`;
          edits.push({ from: at, to: at + text.length, insert: "" });
          items.push({ kind: "del", key, at: at + shift });
          deleted[key] = { id: changeId, latex: text, chip: "" };
          at += text.length;
          shift -= text.length;
        } else if (op === "insert") {
          edits.push({ from: at, insert: text });
          items.push({ kind: "ins", id: own || changeId, from: at + shift, to: at + shift + text.length });
          shift += text.length;
        }
      }
      const end = range.to + shift;
      view.dispatch({
        changes: edits,
        effects: [
          pendingEffect.of({ remove: id }),
          ...changes.effects(items, authors, deleted),
          ...(comment ? view.sciribeComments?.effectsFor(comment, items, { from: range.from, to: end }) || [] : []),
          ...(comment?.refs?.length && view.sciribeRefLog ? [view.sciribeRefLog.add.of(logEntry(comment.refs))] : []),
        ],
        selection: { anchor: end },
        scrollIntoView: true,
        userEvent: "input.ai",
      });
      changes.showFirst?.([...new Set(items.map((i) => (i.kind === "del" ? deleted[i.key]?.id : i.id)))]);
      return true;
    },
    // Ask's edit at the cursor: the new paragraphs as one tracked insertion there.
    insertPending(id, paragraphs, changeId, author) {
      const range = view.state.field(pendingField).get(id);
      if (!range) return false;
      const text = spaced(range, paragraphs);
      if (!text) return false;
      view.dispatch({
        changes: { from: range.from, insert: text },
        effects: [
          pendingEffect.of({ remove: id }),
          ...changes.effects([{ kind: "ins", id: changeId, from: range.from, to: range.from + text.length }], { [changeId]: author }, {}),
        ],
        selection: { anchor: range.from + text.length },
        scrollIntoView: true,
        userEvent: "input.ai",
      });
      return true;
    },
  };

  // The view's text as it is and as it would be with an AI result (`text` in place of
  // the pending range, or inserted there for Ask's new text), so Python can test that
  // it compiles before it is applied (step 10b-4).
  api.textWith = (id, text, insert) => {
    const range = view.state.field(pendingField).get(id);
    if (!range) return null;
    const before = view.state.doc.toString();
    const middle = insert ? spaced(range, [text]) : text;
    const to = insert ? range.from : range.to;
    return { before, after: before.slice(0, range.from) + middle + before.slice(to) };
  };

  // For the toolbar (selection_toolbar.js) and the Ask box (ask_box.js).
  api.toolbarHost = (asking) => ({
    selection: () => view.state.selection.main,
    blockOnly: () => isLatexBlockOnly(view.state.sliceDoc(view.state.selection.main.from, view.state.selection.main.to)),
    focused: () => view.hasFocus,
    editable: () => view.dom.offsetParent !== null,
    asking,
    coords: (pos) => view.coordsAtPos(pos),
    subscribe(update) {
      listeners.push((u) => (u.focusChanged && !view.hasFocus ? setTimeout(update, 0) : update()));
    },
  });
  api.askHost = {
    editable: () => view.dom.offsetParent !== null,
    begin: (id) => api.beginAsk(id),
    range: (id) => api.pendingRange(id),
    data: (id) => api.askData(id),
    cancel: (id) => api.cancelPending(id),
    select(range) {
      view.dispatch({ selection: { anchor: range.from, head: range.to } });
      view.focus();
    },
    coords: (pos) => view.coordsAtPos(pos),
  };
  return api;
}
