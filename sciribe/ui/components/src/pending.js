// Ranges waiting for an AI result. The range is captured when the action starts
// and mapped through every later edit, so the user can keep typing while the
// model works. When the result arrives it is applied as a tracked change.

import { Extension } from "@tiptap/core";
import { Plugin, PluginKey, TextSelection } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import { FIELD_TYPES } from "./fields.js";
import { finishAiChange } from "./tracked_changes.js";
import { piecesToNodes } from "./latex_pieces.js";
import { logEntry, OWN_LOG } from "./ref_log.js";
import { contextText, isBlockOnly, selectionBlocks } from "./ai_blocks.js";
import { footnoteNumbers, footnotesByNumber, isFootnote } from "./footnote.js";

import { tx } from "./text.js";
// The parts of the paper a range touches: field names, or "body" for everything else.
function partsIn(doc, from, to) {
  const parts = new Set();
  doc.nodesBetween(from, to, (node) => {
    parts.add(FIELD_TYPES.includes(node.type.name) ? node.type.name : "body");
    return false;
  });
  return parts;
}

const pendingKey = new PluginKey("sciribePending");

export const PendingRanges = Extension.create({
  name: "pendingRanges",

  addProseMirrorPlugins() {
    return [
      new Plugin({
        key: pendingKey,
        state: {
          init: () => new Map(),
          apply(tr, ranges) {
            const meta = tr.getMeta(pendingKey);
            const next = new Map();
            for (const [id, r] of ranges) {
              if (r.point) {
                // A place, not a range (Ask at the cursor).
                const at = tr.mapping.map(r.from, -1);
                next.set(id, { from: at, to: at, point: true });
                continue;
              }
              const from = tr.mapping.map(r.from, 1);
              const to = tr.mapping.map(r.to, -1);
              if (to > from) next.set(id, { from, to });
            }
            if (meta?.add) next.set(meta.add.id, { ...meta.add });
            if (meta?.remove) next.delete(meta.remove);
            return next;
          },
        },
        props: {
          decorations(state) {
            const ranges = pendingKey.getState(state);
            const decos = [...ranges.values()]
              .filter((r) => !r.point)
              .map((r) => Decoration.inline(r.from, r.to, { class: "sc-pending" }));
            return DecorationSet.create(state.doc, decos);
          },
        },
      }),
    ];
  },
});

// The visible text of a range (deleted-but-pending text and the fields' labels, such
// as "Abstract—", are skipped), with the
// document position of each character; null marks a paragraph break.
// A footnote (step 7a-2) reads as its marker, ⟦fn2⟧, every character the footnote; or,
// with `notes` false (the paper's context), as nothing.
export function textWithPositions(doc, from, to, notes = true) {
  let text = "";
  const positions = [];
  let started = false;
  let numbers = null;
  doc.nodesBetween(from, to, (node, pos) => {
    if (node.isTextblock) {
      if (started) {
        text += "\n";
        positions.push(null);
      }
      started = true;
      return true;
    }
    if (node.type.name === "footnote") {
      if (!notes || pos < from || pos >= to || node.marks.some((m) => m.type.name === "deletion")) return false;
      numbers = numbers || footnoteNumbers(doc);
      for (const ch of `⟦fn${numbers.get(pos)}⟧`) {
        text += ch;
        positions.push(pos);
      }
      return false;
    }
    const piece = node.type.name === "latexInline";
    if (!node.isText && !piece) return true;
    if (node.marks.some((m) => m.type.name === "deletion" || m.type.name === "fieldLabel")) return false;
    if (piece) {
      // An inline LaTeX piece reads as its source; every character is the piece.
      if (pos < from || pos >= to) return false;
      for (const ch of node.attrs.source) {
        text += ch;
        positions.push(pos);
      }
      return false;
    }
    const start = Math.max(from, pos);
    const end = Math.min(to, pos + node.text.length);
    for (let p = start; p < end; p++) {
      text += node.text[p - pos];
      positions.push(p);
    }
    return false;
  });
  return { text, positions };
}

// The parts of the paper the AI actions work on. The title and keywords get their own
// actions in Phase 3 (Suggest title, Suggest keywords: PLAN.md §2.4).
const AI_PARTS = { body: true, abstract: true };

// Null when nothing is selected; { refused: message } when the selection is not one
// part the actions work on.
// The selection for an action that leaves the text as it is (Explain): its text and
// the paper's context, or why it can't be used; null when nothing is selected.
export function readSelection(editor) {
  const { from, to, empty } = editor.state.selection;
  if (empty) return null;
  const parts = partsIn(editor.state.doc, from, to);
  if (parts.size > 1) return { refused: tx("editor.pending.select_text_in_one_part") };
  const [part] = parts;
  if (!AI_PARTS[part]) return { refused: tx("editor.pending.this_works_on_the_paper", { part }) };
  const { text } = textWithPositions(editor.state.doc, from, to);
  // The figures, tables, equations… in it, described for the AI (step 6a-1b).
  const blocks = selectionBlocks(editor, from, to);
  if (!text.trim() && !blocks.length) return null;
  return { text, from, to, context: paperContext(editor.state.doc, from, to, part, editor), blocks, blockOnly: isBlockOnly(editor.state.doc, from, to) };
}

// Without a selection (Find citations at the cursor, step 8b): the paragraph holding the
// cursor, as text, with where the cursor is in it; or why it can't be used.
export function readCursorParagraph(editor) {
  const { $from, from, empty } = editor.state.selection;
  if (!empty || !$from.parent.isTextblock) return null;
  const top = $from.depth >= 1 ? $from.node(1).type.name : "";
  const part = FIELD_TYPES.includes(top) ? top : "body";
  if (!AI_PARTS[part]) return { refused: tx("editor.pending.this_works_on_the_paper", { part }) };
  const start = $from.start();
  const end = $from.end();
  const { text, positions } = textWithPositions(editor.state.doc, start, end);
  if (!text.trim()) return null;
  const offset = positions.findIndex((p) => p != null && p >= from);
  return { text, offset: offset < 0 ? text.length : offset, from: start, to: end };
}

// The same, and the range is marked as waiting for the AI's result (a changing action).
export function beginPending(editor, id) {
  const selection = readSelection(editor);
  if (!selection || selection.refused) return selection;
  // These actions change text: a figure, table or equation alone has none to change.
  if (!selection.text.trim() || selection.blockOnly) return { refused: BLOCK_REFUSED };
  const { from, to } = selection;
  editor.view.dispatch(editor.state.tr.setMeta(pendingKey, { add: { id, from, to } }).setMeta("addToHistory", false));
  return { id, text: selection.text, context: selection.context };
}

// A range marked as an AI action's place (Literature review's text, step 9d), as
// beginPending marks the selection; a point when from === to.
export function markPending(editor, id, from, to) {
  editor.view.dispatch(editor.state.tr.setMeta(pendingKey, { add: { id, from, to, point: from === to } }).setMeta("addToHistory", false));
}

// Ask (PLAN.md §2.4): the selection, or the place of the cursor without one, marked
// while the request is written and answered. Also the paper's sections, so Python can
// find the ones the request names.
export function beginAsk(editor, id) {
  const { from, empty: collapsed } = editor.state.selection;
  // A selection with no visible text (a right-click in WebKit can select the line
  // break under the pointer) counts as the cursor.
  const to = editor.state.selection.to;
  const empty = collapsed || (!textWithPositions(editor.state.doc, from, to).text.trim() && !selectionBlocks(editor, from, to).length);
  let selection;
  if (empty) {
    const $from = editor.state.doc.resolve(from);
    const part = $from.depth ? $from.node(1).type.name : "body";
    if (FIELD_TYPES.includes(part)) {
      return { refused: tx("editor.pending.ask_at_the_cursor_works", { part }) };
    }
    selection = { text: "", from, to: from, context: paperContext(editor.state.doc, from, from, "body", editor) };
  } else {
    selection = readSelection(editor);
    if (!selection || selection.refused) return selection || { refused: tx("editor.pending.select_some_text_or_place") };
  }
  const add = { id, from: selection.from, to: selection.to, point: empty };
  editor.view.dispatch(editor.state.tr.setMeta(pendingKey, { add }).setMeta("addToHistory", false));
  return { id };
}

export const BLOCK_REFUSED = tx("editor.pending.this_changes_text_select_text");

// What Ask sends when the request is sent: the marked text as it is now (the user may
// have typed elsewhere meanwhile), the paper's context and its sections.
export function askData(editor, id) {
  const doc = editor.state.doc;
  const range = pendingKey.getState(editor.state).get(id);
  if (!range) return null;
  const [part] = range.point ? ["body"] : partsIn(doc, range.from, range.to);
  const text = range.point ? "" : textWithPositions(doc, range.from, range.to).text;
  const blocks = range.point ? [] : selectionBlocks(editor, range.from, range.to);
  const blockOnly = !range.point && isBlockOnly(doc, range.from, range.to);
  return { id, text, context: paperContext(doc, range.from, range.to, part, editor), sections: paperSections(doc), blocks, blockOnly };
}

// The marked range or place, to put the selection back when Ask is cancelled.
export function pendingRange(editor, id) {
  return pendingKey.getState(editor.state).get(id) || null;
}

// New text as tracked insertions: "at" the place (Ask's edit without a selection) or
// "after" its paragraph. An empty paragraph at the place
// is filled; otherwise the paragraphs go after the one holding the place, or into it at
// the cursor when the cursor is inside its text.
// "replace" (Literature review's Build, step 9d): the marked text becomes a tracked
// deletion and the paragraphs go after the paragraph holding its end. `comment`: a
// comment card put on the new text (the review's flagged citations).
export function insertPending(editor, id, paragraphs, changeId, author, mode, comment = null) {
  const state = editor.state;
  const range = pendingKey.getState(state).get(id);
  // Each item is text (a paragraph) or { kind, text, level, runs } (Python's
  // plain.blocks): a paragraph, a bullet or ordered list item, a heading, a quotation
  // or a LaTeX block (displayed maths); runs carry bold, italic and strike.
  const items = (paragraphs || [])
    .map((p) => (typeof p === "string" ? { kind: "paragraph", text: p } : p))
    .map((p) => ({ ...p, text: (p.text || "").trim() }))
    .filter((p) => p.text);
  if (!range || !items.length) return false;
  const schema = state.schema;
  const mark = schema.marks.insertion.create({ changeId, author });
  const inline = (item) =>
    (item.runs || [{ text: item.text }]).flatMap((run) => {
      const marks = ["bold", "italic", "strike"].filter((m) => run[m] && schema.marks[m]).map((m) => schema.marks[m].create());
      return run.text ? withFootnotes(schema, run.text, [...marks, mark], new Map()) : [];
    });
  const para = (item) => schema.nodes.paragraph.create(null, inline(typeof item === "string" ? { text: item } : item));
  const nodes = blockNodes(schema, items, para, { changeId, author });
  const plain = items.every((p) => p.kind === "paragraph");
  const size = nodes.reduce((n, node) => n + node.nodeSize, 0);
  const $at = state.doc.resolve(range.to);
  const depth = Math.max(1, $at.depth);
  const block = $at.node(depth);
  const tr = state.tr;
  let end;
  if (mode === "replace") {
    const del = schema.marks.deletion.create({ changeId, author });
    state.doc.nodesBetween(range.from, range.to, (node, pos) => {
      if (!node.isInline || node.marks.some((m) => m.type.name === "deletion")) return true;
      tr.addMark(Math.max(pos, range.from), Math.min(pos + node.nodeSize, range.to), del);
      return false;
    });
    const after = $at.after(1);
    tr.insert(after, nodes);
    end = after + size - 1;
  } else if (mode === "at" && block.isTextblock && block.content.size === 0 && block.type.name === "paragraph") {
    const start = $at.before(depth);
    tr.replaceWith(start, start + block.nodeSize, nodes);
    end = start + size - 1;
  } else if (plain && mode === "at" && $at.parentOffset > 0 && $at.parentOffset < $at.parent.content.size) {
    const words = items.flatMap((p, k) => (k ? [schema.text(" ", [mark]), ...inline(p)] : inline(p)));
    tr.insert(range.to, words);
    end = range.to + words.reduce((n, node) => n + node.nodeSize, 0);
  } else {
    // Lists and headings go between paragraphs, after the one holding the place.
    const top = $at.depth >= 1 ? 1 : depth;
    const after = mode === "at" && $at.parentOffset === 0 && plain ? $at.before(depth) : $at.after(top);
    tr.insert(after, nodes);
    end = after + size - 1;
  }
  tr.setMeta(pendingKey, { remove: id });
  tr.setSelection(TextSelection.near(tr.doc.resolve(Math.min(end, tr.doc.content.size)), -1));
  if (comment) addAiComment(tr, [changeId], comment);
  editor.view.dispatch(finishAiChange(editor, tr, [changeId]));
  return true;
}

// A comment card by the AI on everything these changes touch (its lines: citations).
function addAiComment(tr, ids, comment) {
  const want = new Set(ids);
  let from = null;
  let to = null;
  tr.doc.descendants((node, pos) => {
    if (!node.isInline) return true;
    if (node.marks.some((m) => m.type.name === "insertion" && want.has(m.attrs.changeId))) {
      from = from === null ? pos : Math.min(from, pos);
      to = to === null ? pos + node.nodeSize : Math.max(to, pos + node.nodeSize);
    }
    return false;
  });
  if (from === null || from >= to) return;
  tr.addMark(from, to, tr.doc.type.schema.marks.comment.create({ id: comment.id }));
  const data = { id: comment.id, author: "AI", time: new Date().toISOString().replace(/\.\d+Z$/, "Z"), text: comment.text, resolved: false, replies: [], citations: comment.lines };
  tr.setDocAttribute("comments", [...(tr.doc.attrs.comments || []), data]);
}

// The nodes for the items: paragraphs and headings as they are, list items gathered
// into lists, nested by their level, quotations' paragraphs into one quotation, and a
// LaTeX block new as a whole (its source all one insertion).
function blockNodes(schema, items, para, change) {
  const out = [];
  let i = 0;
  const listOf = (kind, level) => {
    const listItems = [];
    while (i < items.length && (items[i].kind === "bullet" || items[i].kind === "ordered") && (items[i].level || 0) >= level) {
      const item = items[i];
      if ((item.level || 0) > level) {
        if (!listItems.length) {
          items[i] = { ...item, level }; // nothing to nest it in: an item of this level
          continue;
        }
        // A deeper item: a list nested in the last item.
        const nested = listOf(item.kind, item.level || 0);
        const last = listItems.pop();
        listItems.push(schema.nodes.listItem.create(null, [...last.content.content, nested]));
        continue;
      }
      if (item.kind !== kind) break;
      listItems.push(schema.nodes.listItem.create(null, [para(item)]));
      i++;
    }
    return schema.nodes[kind === "ordered" ? "orderedList" : "bulletList"].create(null, listItems);
  };
  while (i < items.length) {
    const item = items[i];
    if (item.kind === "bullet" || item.kind === "ordered") {
      out.push(listOf(item.kind, item.level || 0));
    } else if (item.kind === "heading") {
      out.push(schema.nodes.heading.create({ level: Math.min(Math.max(item.level || 1, 1), 3) }, para(item).content));
      i++;
    } else if (item.kind === "quote" && schema.nodes.blockquote) {
      const paragraphs = [];
      while (i < items.length && items[i].kind === "quote") paragraphs.push(para(items[i++]));
      out.push(schema.nodes.blockquote.create(null, paragraphs));
    } else if (item.kind === "latex" && schema.nodes.latexBlock) {
      const { changeId: id, author } = change;
      const changes = [{ kind: "insertion", id, author, from: 0, to: item.text.length }];
      out.push(schema.nodes.latexBlock.create({ source: item.text, changes }));
      i++;
    } else {
      out.push(para(item));
      i++;
    }
  }
  return out;
}

// The body's visible text before its first heading (after the fields).
export function openingText(doc) {
  let from = null;
  let to = null;
  doc.forEach((node, offset) => {
    if (to !== null || FIELD_TYPES.includes(node.type.name)) return;
    if (from === null) from = offset;
    if (node.type.name === "heading") to = offset;
  });
  if (from === null) return "";
  return textWithPositions(doc, from, to ?? doc.content.size, false).text.trim();
}

// Every heading's section as visible text: from after the heading to the next heading
// of its level or higher.
export function paperSections(doc) {
  const blocks = [];
  doc.forEach((node, offset) => blocks.push({ node, pos: offset }));
  const level = (node) => (node.type.name === "heading" ? node.attrs.level || 1 : 0);
  const sections = [];
  blocks.forEach((b, i) => {
    const l = level(b.node);
    if (!l) return;
    let end = i + 1;
    while (end < blocks.length && !(level(blocks[end].node) && level(blocks[end].node) <= l)) end++;
    const from = b.pos + b.node.nodeSize;
    const to = end < blocks.length ? blocks[end].pos : doc.content.size;
    sections.push({
      level: l,
      heading: textWithPositions(doc, b.pos, from, false).text.trim(),
      text: to > from ? textWithPositions(doc, from, to, false).text.trim() : "",
      // For the outline (step 11): where the heading is, its id, the role chosen.
      pos: b.pos,
      id: b.node.attrs.id,
      chosen: b.node.attrs.role || "",
      lastReview: Boolean(b.node.attrs.lastReview),
    });
  });
  return sections;
}

// What the AI is told about the paper besides the selection (PLAN.md §8.5): the title,
// the abstract, the outline and the section around the selection, as visible text.
// Python decides how much of it to send (core/ai/context.py).
function paperContext(doc, from, to, part, editor = null) {
  const visible = (pos, node) => textWithPositions(doc, pos, pos + node.nodeSize, false).text.trim();
  const blocks = [];
  doc.forEach((node, offset) => blocks.push({ node, pos: offset }));
  const field = (name) => {
    const b = blocks.find((x) => x.node.type.name === name);
    return b ? visible(b.pos, b.node) : "";
  };
  const level = (node) => (node.type.name === "heading" ? node.attrs.level || 1 : 0);
  const outline = blocks
    .filter((b) => level(b.node))
    .map((b) => ({ level: level(b.node), text: visible(b.pos, b.node) }));
  let heading = "";
  let before = "";
  let after = "";
  if (part === "body") {
    // The block holding the start of the selection and the one holding its end.
    const first = blocks.findIndex((b) => b.pos + b.node.nodeSize > from);
    let last = blocks.findIndex((b) => b.pos + b.node.nodeSize >= to);
    if (last < 0) last = blocks.length - 1;
    // The section: back to the nearest heading, on to the next heading of that level
    // or higher (or the end); the body starts after the fields.
    let start = first;
    while (start > 0 && !level(blocks[start].node) && !FIELD_TYPES.includes(blocks[start - 1].node.type.name)) start--;
    const sectionLevel = level(blocks[start].node);
    if (sectionLevel) heading = visible(blocks[start].pos, blocks[start].node);
    let end = last + 1;
    while (end < blocks.length) {
      const l = level(blocks[end].node);
      if (l && (!sectionLevel || l <= sectionLevel)) break;
      end++;
    }
    const sectionFrom = blocks[start].pos + (sectionLevel ? blocks[start].node.nodeSize : 0);
    const sectionTo = end < blocks.length ? blocks[end].pos : doc.content.size;
    // Other figures, tables… there marked as blocks (step 6a-1b), with an editor.
    const textOf = (a, z) => textWithPositions(doc, a, z, false).text;
    const around = (a, z) => (editor ? contextText(editor, a, z, textOf) : textOf(a, z).trim());
    if (from > sectionFrom) before = around(sectionFrom, from);
    if (sectionTo > to) after = around(to, sectionTo);
  }
  return { part, title: field("title"), abstract: field("abstract"), outline, heading, before, after };
}

// New text with footnote markers (⟦fn2⟧, step 7a-2): each marker the paper's footnote of
// that number, new here (a footnote the AI moved); a marker of none is left out.
function withFootnotes(schema, text, marks, notes) {
  const out = [];
  let at = 0;
  for (const m of text.matchAll(/⟦fn(\d+)⟧/g)) {
    if (m.index > at) out.push(...piecesToNodes(schema, text.slice(at, m.index), marks));
    const note = notes.get(Number(m[1]));
    if (note) out.push(note.type.create(note.attrs, note.content, marks));
    at = m.index + m[0].length;
  }
  if (at < text.length) out.push(...piecesToNodes(schema, text.slice(at), marks));
  return out;
}

export function cancelPending(editor, id) {
  editor.view.dispatch(editor.state.tr.setMeta(pendingKey, { remove: id }).setMeta("addToHistory", false));
}

// segments: [["equal"|"delete"|"insert", text], ...] describing how the original
// text of the range becomes the AI's text (computed in Python, core/document/diff.py).
// `comment`: an AI comment on the passage, put in in the same step ({id, text,
// lines}: Refine & cite's papers, step 8c-2d; `refs`, references added with it, as
// ref_log.js keeps them), so one Undo takes back all of it.
export function applyPending(editor, id, segments, changeId, author, comment = null) {
  const state = editor.state;
  const range = pendingKey.getState(state).get(id);
  if (!range) return false;
  const { positions } = textWithPositions(state.doc, range.from, range.to);
  const schema = state.schema;
  const attrs = { changeId, author };
  const deletions = [];
  const insertions = [];
  let i = 0;
  // Where to insert text that the diff places before character `index`: just
  // before that character, or after the previous one at a paragraph break.
  const posAt = (index) => {
    if (index < positions.length && positions[index] !== null) return positions[index];
    for (let k = index - 1; k >= 0; k--) if (positions[k] !== null) return positions[k] + 1;
    for (let k = index; k < positions.length; k++) if (positions[k] !== null) return positions[k];
    return range.from;
  };
  const own = new Set(); // change ids of insertions of their own (Refine & cite's citations)
  for (const [op, text, id] of segments) {
    if (op === "equal") {
      i += text.length;
    } else if (op === "delete") {
      for (let k = i; k < i + text.length; k++) {
        const p = positions[k];
        if (p === null || p === undefined) continue;
        const last = deletions[deletions.length - 1];
        if (last && last.from <= p && last.to > p) continue; // a piece's next character
        if (isFootnote(state.doc.nodeAt(p))) {
          // A footnote moved by the AI (step 7a-2): pending deletion as a whole here.
          if (!(last?.node && last.from === p)) deletions.push({ from: p, to: p + 1, node: true });
          continue;
        }
        if (last && last.to === p && !last.node) last.to = p + 1;
        else deletions.push({ from: p, to: p + 1 });
      }
      i += text.length;
    } else if (op === "insert") {
      // A new paragraph inside a selection is kept as a space in Phase 0.
      insertions.push({ pos: posAt(i), text: text.replace(/\s*\n+\s*/g, " "), id });
      if (id) own.add(id);
    }
  }
  const tr = state.tr;
  for (const d of deletions) {
    if (d.node) tr.addNodeMark(d.from, schema.marks.deletion.create(attrs));
    else tr.addMark(d.from, d.to, schema.marks.deletion.create(attrs));
  }
  const notes = footnotesByNumber(state.doc);
  // Insertions at the same place keep their order: later ones first.
  const ordered = insertions.map((ins, n) => ({ ...ins, n })).sort((a, b) => b.pos - a.pos || b.n - a.n);
  for (const ins of ordered) {
    const mark = schema.marks.insertion.create(ins.id ? { changeId: ins.id, author } : attrs);
    if (ins.text) tr.insert(ins.pos, withFootnotes(schema, ins.text, [mark], notes));
  }
  tr.setMeta(pendingKey, { remove: id });
  // Put the cursor after the change, so the result is in plain view.
  const end = Math.min(tr.mapping.map(range.to, 1), tr.doc.content.size);
  tr.setSelection(TextSelection.near(tr.doc.resolve(end), -1));
  if (comment) {
    // On the whole passage (step 8c-2d: a line finds its sentence there, in the new
    // wording or the original), and on any change reaching past it.
    const ids = new Set([changeId, ...own]);
    let from = tr.mapping.map(range.from, -1);
    let to = tr.mapping.map(range.to, 1);
    tr.doc.descendants((node, pos) => {
      if (!node.isInline) return true;
      if (node.marks.some((m) => (m.type.name === "insertion" || m.type.name === "deletion") && ids.has(m.attrs.changeId))) {
        from = Math.min(from, pos);
        to = Math.max(to, pos + node.nodeSize);
      }
      return false;
    });
    if (from < to) {
      tr.addMark(from, to, schema.marks.comment.create({ id: comment.id }));
      const data = { id: comment.id, author: "AI", time: new Date().toISOString().replace(/\.\d+Z$/, "Z"), text: comment.text, resolved: false, replies: [], citations: comment.lines };
      tr.setDocAttribute("comments", [...(tr.doc.attrs.comments || []), data]);
    }
    if (comment.refs?.length) tr.setMeta(OWN_LOG, true).setDocAttribute("referenceLog", [...(tr.doc.attrs.referenceLog || []), logEntry(comment.refs)]);
  }
  editor.view.dispatch(finishAiChange(editor, tr, [changeId, ...own]));
  return true;
}
