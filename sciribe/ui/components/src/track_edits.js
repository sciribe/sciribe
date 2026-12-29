// Track changes for the user's own edits (PLAN.md §2.4), as in Word. While it is on,
// every edit the user makes becomes a tracked change with their name:
// - typed or pasted text is an insertion; typing next to one's own insertion joins it,
//   so a sentence typed in one go is one change;
// - deleted text stays, struck through, as a deletion; deleting text that is itself an
//   unaccepted insertion (one's own, or the AI's) removes it outright;
// - replacing a selection is one change: the old text struck through, the new after it.
// Only text, keyword chips and inline LaTeX pieces are tracked, and figures and tables
// inserted or deleted as a whole (step 3d: the change is the block's `change`
// attribute, { kind, id, author }), and LaTeX blocks (equations) deleted as a whole
// (step 4a-1; their source a pending deletion); edits inside a figure or table that is
// itself a pending insertion are not, it is new as a whole. Formatting, styles,
// paragraph breaks, rows and columns are not. Changes made from code (AI results, accepting and
// rejecting, opening a document) carry NO_TRACK and are left as they are; Undo and
// Redo too.

import { Extension } from "@tiptap/core";
import { Fragment, Slice } from "@tiptap/pm/model";
import { Plugin, PluginKey, TextSelection } from "@tiptap/pm/state";
import { Mapping, ReplaceStep } from "@tiptap/pm/transform";
import { wholeInsertion } from "./source_changes.js";

export const NO_TRACK = "sciribeNoTrack";
const key = new PluginKey("sciribeTrackEdits");

const tracked = (node) => node.isText || node.type.name === "keyword" || node.type.name === "latexInline" || node.type.name === "footnote";
// A footnote (step 7a) inside [from, to] is tracked as a whole, a mark on it (its text
// keeps its own changes); one the range only reaches into: its text is.
function markFootnote(tr, node, pos, from, to, mark) {
  if (pos < from || pos + node.nodeSize > to) return true;
  if (!markOf(node, "insertion") && !markOf(node, "deletion")) tr.addNodeMark(pos, mark); // marks move nothing
  return false;
}
// Figures, tables and statements: tracked as a whole (steps 3d, 4b-1).
export const FLOATS = ["figure", "tableFigure", "statement"];
export const isFloat = (node) => FLOATS.includes(node?.type.name);
// Inside a figure or table that is a pending insertion: edits there aren't tracked.
function inNewFloat(doc, pos) {
  const $pos = doc.resolve(Math.max(0, Math.min(pos, doc.content.size)));
  // A footnote that is new as a whole (step 7a): its text is part of it.
  if ($pos.parent.type.name === "footnote") return !!markOf($pos.parent, "insertion");
  for (let d = $pos.depth; d > 0; d--) {
    const node = $pos.node(d);
    if (isFloat(node)) return node.attrs.change?.kind === "insertion";
  }
  return false;
}
function inFootnote(doc, pos) {
  const $pos = doc.resolve(Math.max(0, Math.min(pos, doc.content.size)));
  return $pos.parent.type.name === "footnote";
}
const markOf = (node, name) => node?.marks.find((m) => m.type.name === name) || null;
export const newId = () => `u${Math.random().toString(36).slice(2, 10)}`;

// The deleted content as it is put back: unaccepted insertions dropped, text already
// struck kept as it is, the rest struck through as `mark`. Blocks without text (LaTeX,
// page breaks, the authors) are not put back. `kept` says whether any text was.
function strike(fragment, mark, kept) {
  const out = [];
  fragment.forEach((node) => {
    if (tracked(node)) {
      if (markOf(node, "insertion")) return;
      kept.any = true;
      out.push(markOf(node, "deletion") ? node : node.mark(mark.addToSet(node.marks)));
      return;
    }
    if (isFloat(node)) {
      // A figure or table: gone if it was new, else pending deletion as a whole.
      const change = node.attrs.change;
      if (change?.kind === "insertion") return;
      kept.any = true;
      out.push(change ? node : node.type.create({ ...node.attrs, change: { kind: "deletion", id: mark.attrs.changeId, author: mark.attrs.author } }, node.content, node.marks));
      return;
    }
    if (node.type.name === "latexBlock") {
      // A LaTeX block (an equation, step 4a-1) deleted as a whole: gone if it was new,
      // else its source kept as one pending deletion (it reads as deleted).
      const { source, changes = [] } = node.attrs;
      if (wholeInsertion(node.attrs)) return;
      kept.any = true;
      if (!source.trim() && changes.length && changes.every((c) => c.kind === "deletion")) {
        out.push(node);
        return;
      }
      const deletion = { kind: "deletion", id: mark.attrs.changeId, author: mark.attrs.author, from: 0, to: 0, text: source };
      out.push(node.type.create({ ...node.attrs, source: "", changes: [deletion] }));
      return;
    }
    if (node.isLeaf) return;
    out.push(node.copy(strike(node.content, mark, kept)));
  });
  return Fragment.from(out);
}

// The user's change next to `pos`, of either kind, to join (one change per run).
function ownChangeAt(doc, pos, author) {
  const $pos = doc.resolve(pos);
  for (const node of [$pos.nodeBefore, $pos.nodeAfter]) {
    for (const name of ["insertion", "deletion"]) {
      const mark = node && markOf(node, name);
      if (mark && mark.attrs.author === author) return mark.attrs.changeId;
    }
  }
  return null;
}

export const TrackEdits = Extension.create({
  name: "trackEdits",

  addStorage: () => ({ on: false, author: "" }),

  addProseMirrorPlugins() {
    const storage = this.storage;
    return [
      new Plugin({
        key,
        props: {
          // Text is never typed inside struck-through text: it goes after it.
          handleTextInput(view, from, to, text) {
            if (from !== to) return false;
            const $pos = view.state.doc.resolve(from);
            if (!markOf($pos.nodeBefore, "deletion") || !markOf($pos.nodeAfter, "deletion")) return false;
            let end = from;
            const parent = $pos.parent;
            for (let i = $pos.index(); i < parent.childCount && markOf(parent.child(i), "deletion"); i++) {
              end += parent.child(i).nodeSize;
            }
            const tr = view.state.tr.insertText(text, end);
            tr.removeMark(end, end + text.length, view.state.schema.marks.deletion);
            view.dispatch(tr.setSelection(TextSelection.create(tr.doc, end + text.length)));
            return true;
          },
        },
        appendTransaction(transactions, oldState, newState) {
          if (!storage.on || !storage.author) return null;
          const edits = transactions.filter((t) => t.docChanged);
          if (!edits.length) return null;
          if (edits.some((t) => t.getMeta(NO_TRACK) || t.getMeta("history$"))) return null;
          const tr = track(edits, oldState, newState, storage.author);
          // Marking the change must not drop the formatting being typed (bold on).
          if (tr && newState.storedMarks) tr.setStoredMarks(newState.storedMarks);
          return tr;
        },
      }),
    ];
  },
});

function track(transactions, oldState, newState, author) {
  const { schema } = newState;
  // Each replacement, with where its new content is and where its deleted content
  // goes back, in the final document.
  const found = [];
  transactions.forEach((tr, t) => {
    tr.steps.forEach((step, i) => {
      if (!(step instanceof ReplaceStep)) return;
      const after = new Mapping(tr.mapping.maps.slice(i + 1));
      for (const later of transactions.slice(t + 1)) after.appendMapping(later.mapping);
      // Inside a figure or table that is new as a whole: not tracked.
      if (inNewFloat(tr.docs[i], step.from)) return;
      const deleted = tr.docs[i].slice(step.from, step.to);
      const from = after.map(step.from, -1);
      const to = after.map(step.from + step.slice.size, 1);
      found.push({ deleted, from, to: Math.max(from, to), first: t === 0 && i === 0, step });
    });
  });
  if (!found.length) return null;
  const tr = newState.tr;
  for (const edit of found) {
    // One change per run: joined to the user's change next to it, if any.
    edit.id = ownChangeAt(newState.doc, edit.from, author) || ownChangeAt(newState.doc, edit.to, author) || newId();
    if (edit.to > edit.from) {
      const ins = schema.marks.insertion.create({ changeId: edit.id, author });
      newState.doc.nodesBetween(edit.from, edit.to, (node, pos) => {
        if (isFloat(node) && pos >= edit.from && pos + node.nodeSize <= edit.to) {
          // A figure or table inserted whole: the block is the change, not its text.
          if (node.attrs.change?.kind !== "insertion") tr.setNodeMarkup(pos, null, { ...node.attrs, change: { kind: "insertion", id: edit.id, author } });
          return false;
        }
        if (node.type.name === "footnote") return markFootnote(tr, node, pos, edit.from, edit.to, ins);
        if (!tracked(node)) return true;
        const from = Math.max(pos, edit.from);
        const to = Math.min(pos + node.nodeSize, edit.to);
        tr.removeMark(from, to, schema.marks.deletion);
        tr.removeMark(from, to, schema.marks.insertion);
        tr.addMark(from, to, ins);
        return false;
      });
    }
  }
  let cursor = null;
  for (const edit of found) {
    if (!edit.deleted.size) continue;
    const kept = { any: false };
    const del = schema.marks.deletion.create({ changeId: edit.id, author });
    const content = strike(edit.deleted.content, del, kept);
    if (!kept.any) continue; // only unaccepted insertions or structure: gone, untracked
    const at = tr.mapping.map(edit.from, -1);
    const before = tr.doc.content.size;
    tr.replace(at, at, new Slice(content, edit.deleted.openStart, edit.deleted.openEnd));
    const size = tr.doc.content.size - before;
    // Backspace leaves the cursor before the struck text, so the next one goes on to
    // the left; Delete leaves it after, to go on to the right.
    const old = oldState.selection;
    if (edit.first && old.empty && !edit.step.slice.size) {
      if (old.head === edit.step.to) cursor = at;
      else if (old.head === edit.step.from) cursor = at + size;
    }
  }
  if (!tr.docChanged && !tr.steps.length) return null;
  if (cursor !== null && inFootnote(tr.doc, cursor)) cursor = null; // its box keeps its cursor
  if (cursor !== null) tr.setSelection(TextSelection.near(tr.doc.resolve(Math.min(cursor, tr.doc.content.size))));
  return tr.setMeta(NO_TRACK, true);
}

// What code inserts with NO_TRACK (Insert → Figure, Insert → Table, pasted tables)
// becomes the user's change when Track changes is on, as typing would: figures and
// tables pending insertion as a whole, text marked; one change for the step.
export function trackInserted(editor, tr) {
  const storage = editor.storage.trackEdits;
  if (!storage?.on || !storage.author) return tr;
  const id = newId();
  const author = storage.author;
  const ins = tr.doc.type.schema.marks.insertion.create({ changeId: id, author });
  const ranges = [];
  tr.steps.forEach((step, i) => {
    if (!(step instanceof ReplaceStep) || !step.slice.size) return;
    const after = new Mapping(tr.mapping.maps.slice(i + 1));
    const from = after.map(step.from, -1);
    ranges.push([from, Math.max(from, after.map(step.from + step.slice.size, 1))]);
  });
  for (const [from, to] of ranges) {
    tr.doc.nodesBetween(from, to, (node, pos) => {
      if (isFloat(node) && pos >= from && pos + node.nodeSize <= to) {
        tr.setNodeMarkup(pos, null, { ...node.attrs, change: { kind: "insertion", id, author } });
        return false;
      }
      if (node.type.name === "footnote") return markFootnote(tr, node, pos, from, to, ins);
      if (tracked(node)) {
        tr.addMark(Math.max(pos, from), Math.min(pos + node.nodeSize, to), ins);
        return false;
      }
      return true;
    });
  }
  return tr;
}

// Turn tracking on or off, with the name written into the user's changes.
export function setTracking(editor, on, author) {
  const storage = editor.storage.trackEdits;
  storage.on = !!on;
  storage.author = author || "";
}

export const isTracking = (editor) => !!editor.storage.trackEdits?.on;
