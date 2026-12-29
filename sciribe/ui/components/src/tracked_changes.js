// Tracked changes, built on the free MIT editor (PLAN.md §13: Tiptap's own
// tracked changes are a paid add-on). A change is a group of text ranges that
// share a changeId: insertions (shown underlined) and deletions (struck through).
// Each change gets its author's tag after its last range; its ✓ / ✗ are on a small
// card at the piece under the mouse or the cursor (decided 2026-12-28), so a change of
// many small pieces is decided where it is read.

import { Extension, Mark } from "@tiptap/core";
import { Plugin, PluginKey, TextSelection } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import { iconElement } from "./icons.js";
import { decideSource } from "./source_changes.js";
import { isFloat, NO_TRACK } from "./track_edits.js";

import { tx } from "./text.js";
const changeAttributes = {
  changeId: {
    default: null,
    parseHTML: (el) => el.getAttribute("data-change"),
    renderHTML: (attrs) => ({ "data-change": attrs.changeId }),
  },
  author: {
    default: null,
    parseHTML: (el) => el.getAttribute("data-author"),
    renderHTML: (attrs) => ({ "data-author": attrs.author }),
  },
};

export const Insertion = Mark.create({
  name: "insertion",
  inclusive: false,
  excludes: "deletion",
  addAttributes: () => changeAttributes,
  parseHTML: () => [{ tag: "ins[data-change]" }],
  renderHTML: ({ HTMLAttributes, mark }) => [
    "ins",
    { ...HTMLAttributes, class: "sc-ins", title: tx("editor.tracked_changes.pending_acceptance", { author: mark.attrs.author }) },
    0,
  ],
});

export const Deletion = Mark.create({
  name: "deletion",
  inclusive: false,
  excludes: "insertion",
  addAttributes: () => changeAttributes,
  parseHTML: () => [{ tag: "del[data-change]" }],
  renderHTML: ({ HTMLAttributes, mark }) => [
    "del",
    { ...HTMLAttributes, class: "sc-del", title: tx("editor.tracked_changes.pending_deletion", { author: mark.attrs.author }) },
    0,
  ],
});

// Every range in the document that belongs to a tracked change: text, and keyword
// chips the AI suggested (PLAN.md §2.4).
// A figure or table pending as a whole (step 3d) is one range, `block` set.
function collectChangeRanges(doc, changeId = null) {
  const ranges = [];
  doc.descendants((node, pos) => {
    const change = isFloat(node) && node.attrs.change;
    if (change && (changeId === null || change.id === changeId)) {
      ranges.push({ kind: change.kind, changeId: change.id, author: change.author, from: pos, to: pos + node.nodeSize, block: true });
    }
    const footnote = node.type.name === "footnote"; // step 7a: a mark on the node
    if (!node.isText && node.type.name !== "keyword" && node.type.name !== "latexInline" && !footnote) return;
    for (const mark of node.marks) {
      if (mark.type.name !== "insertion" && mark.type.name !== "deletion") continue;
      if (changeId !== null && mark.attrs.changeId !== changeId) continue;
      ranges.push({
        kind: mark.type.name,
        changeId: mark.attrs.changeId,
        author: mark.attrs.author,
        from: pos,
        to: pos + node.nodeSize,
        mark,
        node: footnote,
      });
    }
  });
  return ranges;
}

// A LaTeX block's pending changes (step 10b): ranges in its source, which reads as if
// they were accepted. { kind: "insertion"|"deletion", id, author, from, to, text }.
function sourceChanges(doc) {
  const out = [];
  doc.descendants((node, pos) => {
    if (node.type.name !== "latexBlock") return true;
    for (const c of node.attrs.changes || []) out.push({ pos, node, change: c });
    return false;
  });
  return out;
}

// Accept or reject a LaTeX block's changes that `pick` chooses; the ids decided.
function resolveSource(tr, pick, accept) {
  const ids = new Set();
  const blocks = new Map();
  for (const { pos, node, change } of sourceChanges(tr.doc)) {
    if (!pick(change)) continue;
    if (!blocks.has(pos)) blocks.set(pos, { node, chosen: [] });
    blocks.get(pos).chosen.push(change);
    ids.add(change.id);
  }
  // From the end, so a block taken out doesn't move the ones before it.
  for (const [pos, { node, chosen }] of [...blocks].sort((a, b) => b[0] - a[0])) {
    const { source, changes } = decideSource(node.attrs.source, node.attrs.changes || [], chosen, accept);
    // A block that was new as a whole (Ask's equation) goes when it is rejected.
    if (!source.trim()) tr.delete(pos, pos + node.nodeSize);
    else tr.setNodeMarkup(pos, null, { ...node.attrs, source, changes });
  }
  return ids;
}

// Marks and LaTeX blocks alike: the changes `pick` chooses, accepted or rejected, as
// one step; false when there is none.
function decide(state, dispatch, ranges, pick, accept) {
  const inBlocks = sourceChanges(state.doc).some(({ change }) => pick(change));
  if (!ranges.length && !inBlocks) return false;
  if (!dispatch) return true;
  const tr = state.tr;
  if (ranges.length) resolveRanges(tr, ranges, accept);
  const ids = resolveSource(tr, pick, accept);
  const before = tr.getMeta(DECIDED)?.ids || [];
  tr.setMeta(NO_TRACK, true);
  tr.setMeta(DECIDED, { ids: [...new Set([...before, ...ids])], accept });
  dispatch(tr);
  return true;
}

// Accept or reject: keep the insertions and drop the deletions, or the reverse.
// A paragraph made only of removed text (one Ask inserted, say) goes with it, rather
// than staying behind empty.
// The changes a transaction accepted or rejected, for the AI history: {ids, accept}.
export const DECIDED = "sciribeDecided";

function resolveRanges(tr, ranges, accept) {
  tr.setMeta(NO_TRACK, true); // deciding on a change is not itself a change
  tr.setMeta(DECIDED, { ids: [...new Set(ranges.map((r) => r.changeId))], accept });
  const removeKind = accept ? "deletion" : "insertion";
  for (const r of ranges) {
    if (r.kind === removeKind) continue;
    // A figure or table kept: no longer pending.
    if (r.block) tr.setNodeMarkup(r.from, null, { ...tr.doc.nodeAt(r.from).attrs, change: null });
    else if (r.node) tr.removeNodeMark(r.from, r.mark); // a footnote: its text's own marks stay
    else tr.removeMark(r.from, r.to, r.mark.type);
  }
  const removed = ranges.filter((r) => r.kind === removeKind && !r.block);
  // Figures and tables, and footnotes (with whatever changes their text holds).
  const floats = ranges.filter((r) => r.kind === removeKind && (r.block || r.node));
  const blocks = [...floats, ...wholeParagraphs(tr.doc, removed, removeKind)];
  const inBlock = (r) => blocks.some((b) => r !== b && r.from >= b.from && r.to <= b.to);
  const toDelete = [...blocks.filter((b) => !inBlock(b)), ...removed.filter((r) => !r.node && !inBlock(r))].sort((a, b) => b.from - a.from);
  for (const r of toDelete) tr.delete(r.from, r.to);
  return tr;
}

function wholeParagraphs(doc, ranges, kind) {
  const ids = new Set(ranges.map((r) => r.changeId));
  const marked = (child) =>
    (child.isText || child.type.name === "latexInline" || child.type.name === "footnote") && child.marks.some((m) => m.type.name === kind && ids.has(m.attrs.changeId));
  // A paragraph or heading whose text is all removed; a list, list item or quotation
  // all of whose paragraphs are (Ask's new list goes as a whole, not as empty bullets).
  const gone = (node) => {
    if (node.isTextblock) {
      if (!["paragraph", "heading"].includes(node.type.name) || node.childCount === 0) return false;
      let all = true;
      node.forEach((child) => {
        if (!marked(child)) all = false;
      });
      return all;
    }
    if (!["bulletList", "orderedList", "listItem", "blockquote"].includes(node.type.name) || node.childCount === 0) return false;
    let all = true;
    node.forEach((child) => {
      if (!gone(child)) all = false;
    });
    return all;
  };
  const blocks = [];
  doc.descendants((node, pos) => {
    if (gone(node)) {
      blocks.push({ from: pos, to: pos + node.nodeSize });
      return false;
    }
    return !node.isTextblock;
  });
  return blocks;
}

const buttonsKey = new PluginKey("sciribeChangeButtons");

// "AI" for the assistant; a person's initials, their full name on hover.
export function authorTag(author) {
  const tag = document.createElement("span");
  const ai = author === "AI";
  tag.className = ai ? "sc-change-who sc-change-ai" : "sc-change-who";
  tag.textContent = ai ? "AI" : initials(author);
  tag.title = ai ? tx("editor.tracked_changes.changed_by_the_ai") : tx("editor.tracked_changes.changed_by", { author });
  return tag;
}

function initials(name) {
  const parts = String(name || "?").trim().split(/\s+/);
  return parts.length > 1 ? parts[0][0] + parts.at(-1)[0] : parts[0].slice(0, 2);
}

// `content`: an icon ("icon:checkmark").
export function smallButton(content, cls, title, onPress) {
  const b = document.createElement("button");
  b.type = "button";
  b.append(iconElement(content.slice(5), 12));
  b.className = cls;
  b.title = title;
  b.setAttribute("aria-label", title);
  b.addEventListener("mousedown", (event) => {
    event.preventDefault();
    onPress();
  });
  return b;
}

// After each change, who made it (an "AI" tag, or a person's initials); a click on it
// puts the cursor in the change, which shows its card. Accept all / Reject all are in
// the Review menu and the count is in the status bar (one control per feature).
function buildButtons(doc, editor) {
  const decorations = [];
  const lastEnd = new Map();
  for (const r of collectChangeRanges(doc)) {
    const prev = lastEnd.get(r.changeId);
    if (!prev || r.to > prev.to) lastEnd.set(r.changeId, r);
  }
  // A figure or table pending as a whole: drawn as such (green or struck), its
  // buttons at the end of its caption.
  for (const r of collectChangeRanges(doc)) {
    if (!r.block) continue;
    const deleted = r.kind === "deletion";
    decorations.push(
      Decoration.node(r.from, r.to, {
        class: deleted ? "sc-block-del" : "sc-block-ins",
        "data-change-block": r.changeId,
        title: tx(deleted ? "editor.tracked_changes.pending_deletion" : "editor.tracked_changes.pending_acceptance", { author: r.author }),
      }),
    );
  }
  const buttonsAt = (r) => {
    if (!r.block) return r.to;
    const node = doc.nodeAt(r.from);
    // The caption's end: a figure's own content, a table's first child.
    return node.type.name === "figure" ? r.to - 1 : r.from + 1 + node.child(0).nodeSize - 1;
  };
  for (const [changeId, r] of lastEnd) {
    decorations.push(
      Decoration.widget(
        buttonsAt(r),
        () => {
          const box = document.createElement("span");
          box.className = "sc-change-buttons";
          box.contentEditable = "false";
          const tag = authorTag(r.author);
          tag.title += tx("editor.tracked_changes.click_for");
          tag.addEventListener("mousedown", (event) => {
            event.preventDefault();
            const first = collectChangeRanges(editor.state.doc, changeId)[0];
            if (first) editor.chain().focus().setTextSelection(first.from).run();
          });
          box.append(tag);
          return box;
        },
        { side: 1, key: `buttons-${changeId}`, ignoreSelection: true },
      ),
    );
  }

  return DecorationSet.create(doc, decorations);
}

// An AI result about to be dispatched (PLAN.md §2.4): never tracked as the user's edit,
// and with *Apply AI edits directly* on and Track changes off, accepted at once, in the
// same step, so one Undo takes it back. `ids`: the result's change ids.
export function finishAiChange(editor, tr, ids) {
  tr.setMeta(NO_TRACK, true);
  const direct = editor.storage.trackedChanges?.aiDirect && !editor.storage.trackEdits?.on;
  const ranges = collectChangeRanges(tr.doc).filter((r) => ids.includes(r.changeId));
  if (direct) {
    if (ranges.length) resolveRanges(tr, ranges, true);
  } else if (ranges.length) {
    // The cursor to its first piece, which shows the card there (decided 2026-12-28);
    // only while the writer is still at the passage, not typing elsewhere.
    const from = Math.min(...ranges.map((r) => r.from));
    const to = Math.max(...ranges.map((r) => r.to));
    const sel = tr.selection;
    // The paragraphs the change is in (the whole of a top-level block).
    const $from = tr.doc.resolve(from);
    const $to = tr.doc.resolve(to);
    const start = $from.depth ? $from.before(1) : from;
    const end = $to.depth ? $to.after(1) : to;
    if (sel.to >= start && sel.from <= end) {
      tr.setSelection(TextSelection.create(tr.doc, from)).scrollIntoView();
      tr.setMeta(cardKey, true); // its card shown though the AI menu has the focus
    }
  }
  return tr;
}

// The tracked changes in document order, one entry per change: from, to.
export function changeSpans(doc) {
  const spans = new Map();
  const blockRanges = sourceChanges(doc).map(({ pos, node, change }) => ({
    changeId: change.id,
    from: pos,
    to: pos + node.nodeSize,
  }));
  for (const r of [...collectChangeRanges(doc), ...blockRanges]) {
    const s = spans.get(r.changeId);
    if (!s) spans.set(r.changeId, { changeId: r.changeId, from: r.from, to: r.to });
    else {
      s.from = Math.min(s.from, r.from);
      s.to = Math.max(s.to, r.to);
    }
  }
  return [...spans.values()].sort((a, b) => a.from - b.from);
}

export const TrackedChanges = Extension.create({
  name: "trackedChanges",

  addStorage: () => ({ aiDirect: false }),

  addCommands() {
    return {
      acceptChange:
        (changeId) =>
        ({ state, dispatch }) =>
          decide(state, dispatch, collectChangeRanges(state.doc, changeId), (c) => c.id === changeId, true),
      rejectChange:
        (changeId) =>
        ({ state, dispatch }) =>
          decide(state, dispatch, collectChangeRanges(state.doc, changeId), (c) => c.id === changeId, false),
      // The AI history's Reject: an action's changes still pending.
      rejectChanges:
        (ids) =>
        ({ state, dispatch }) => {
          const ranges = collectChangeRanges(state.doc).filter((r) => ids.includes(r.changeId));
          return decide(state, dispatch, ranges, (c) => ids.includes(c.id), false);
        },
      resolveAll:
        (accept, author = null) =>
        ({ state, dispatch }) => {
          const ranges = collectChangeRanges(state.doc).filter((r) => author === null || r.author === author);
          return decide(state, dispatch, ranges, (c) => author === null || c.author === author, accept);
        },
    };
  },

  addProseMirrorPlugins() {
    const editor = this.editor;
    return [
      new Plugin({
        key: buttonsKey,
        state: {
          init: (_, state) => buildButtons(state.doc, editor),
          apply: (tr, old, _oldState, newState) => (tr.docChanged ? buildButtons(newState.doc, editor) : old),
        },
        props: {
          decorations(state) {
            return buttonsKey.getState(state);
          },
        },
      }),
      new Plugin({
        key: cardKey,
        // Shown at an AI result's first change until the cursor moves (decided 2026-12-28).
        // `focus`: the change whose card shows, lightly highlighted from its first piece
        // to its last, so it is clear what ✓ / ✕ decide (decided 2026-12-28).
        state: {
          init: () => ({ pinned: false, focus: null }),
          apply: (tr, value, _old, state) => {
            const meta = tr.getMeta(cardKey);
            let { pinned, focus } = value;
            if (meta === true) pinned = true;
            else if (pinned) {
              const { from, to } = state.selection; // kept while the cursor stays in a change
              pinned = changeSpans(state.doc).some((sp) => sp.from <= from && to <= sp.to);
            }
            if (meta && typeof meta === "object") focus = meta.focus;
            return { pinned, focus };
          },
        },
        props: {
          decorations(state) {
            const { focus } = cardKey.getState(state);
            const span = focus && changeSpans(state.doc).find((sp) => sp.changeId === focus);
            if (!span) return null;
            return DecorationSet.create(state.doc, [Decoration.inline(span.from, span.to, { class: "sc-change-focus" })]);
          },
        },
        view: (view) => new ChangeCard(view, editor),
      }),
    ];
  },
});

const cardKey = new PluginKey("sciribeChangeCard");
const HIDE_AFTER = 350; // ms after the mouse leaves a change before its card goes

// The ✓ / ✕ card (decided 2026-12-28): above the piece of a change under the mouse, or
// at the cursor when it is in a change; one card, by the text it decides.
class ChangeCard {
  constructor(view, editor) {
    this.view = view;
    this.editor = editor;
    this.hovered = null; // { id, el, x, y } the change piece under the mouse
    this.timer = null;
    this.card = document.createElement("div");
    this.card.className = "sc-change-card";
    this.card.style.display = "none";
    this.card.addEventListener("mouseenter", () => clearTimeout(this.timer));
    this.card.addEventListener("mouseleave", () => this.leave());
    document.body.append(this.card);
    this.onMove = (event) => {
      const el = event.target.closest?.("[data-change], [data-change-block]");
      if (!el || !view.dom.contains(el)) return this.leave();
      clearTimeout(this.timer);
      const id = el.getAttribute("data-change") || el.getAttribute("data-change-block");
      this.hovered = { id, el, x: event.clientX, y: event.clientY };
      this.show();
    };
    this.onOut = (event) => {
      if (!view.dom.contains(event.relatedTarget)) this.leave();
    };
    this.onScroll = () => this.show();
    view.dom.addEventListener("mousemove", this.onMove);
    view.dom.addEventListener("mouseout", this.onOut);
    window.addEventListener("scroll", this.onScroll, true);
    window.addEventListener("resize", this.onScroll);
    // Hidden with its view (the LaTeX view shown): the card goes too.
    this.sizes = new ResizeObserver(() => this.show());
    this.sizes.observe(view.dom);
  }

  leave() {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => {
      this.hovered = null;
      this.show();
    }, HIDE_AFTER);
  }

  update() {
    if (this.hovered && !this.hovered.el.isConnected) this.hovered = null;
    this.show();
  }

  // The change at the cursor: the selection inside one, the editor focused.
  atCursor() {
    const { state } = this.view;
    if (!this.view.hasFocus() && !cardKey.getState(state).pinned) return null;
    const { from, to } = state.selection;
    const span = changeSpans(state.doc).find((s) => s.from <= from && to <= s.to);
    return span ? span.changeId : null;
  }

  show() {
    const card = this.card;
    let id = null;
    let rect = null;
    if (this.hovered) {
      id = this.hovered.id;
      const rects = [...this.hovered.el.getClientRects()];
      // The line of the piece the mouse is on.
      rect = rects.find((r) => this.hovered.y >= r.top - 2 && this.hovered.y <= r.bottom + 2) || rects[0];
    } else if ((id = this.atCursor())) {
      const at = this.view.coordsAtPos(this.view.state.selection.head);
      rect = { left: at.left, top: at.top, bottom: at.bottom };
    }
    const ranges = id ? collectChangeRanges(this.view.state.doc, id) : [];
    const author = ranges[0]?.author ?? sourceAuthor(this.view.state.doc, id);
    const shown = this.view.dom.getClientRects().length > 0;
    if (!id || !rect || author === undefined || !this.view.editable || !shown) {
      card.style.display = "none";
      card.dataset.change = "";
      this.highlight(null);
      return;
    }
    this.highlight(id);
    if (card.dataset.change !== id) {
      card.dataset.change = id;
      const decide = (accept) => () => {
        this.hovered = null;
        if (accept) this.editor.commands.acceptChange(id);
        else this.editor.commands.rejectChange(id);
        this.show();
      };
      card.replaceChildren(
        authorTag(author),
        smallButton("icon:checkmark", "sc-ok", tx("editor.tracked_changes.accept_the_change_by", { author }), decide(true)),
        smallButton("icon:dismiss", "sc-no", tx("editor.tracked_changes.reject_the_change_by", { author }), decide(false)),
      );
    }
    card.style.display = "flex";
    const height = card.offsetHeight || 26;
    const width = card.offsetWidth || 80;
    // Beside the line, in the page's right margin, so no text is covered; above the
    // line when there is no room there.
    const page = this.view.dom.getBoundingClientRect();
    const margin = parseFloat(getComputedStyle(this.view.dom).paddingRight) || 0;
    const room = (this.view.dom.parentElement || this.view.dom).getBoundingClientRect().right;
    const side = page.right - margin + 8;
    if (side + width <= Math.min(room, window.innerWidth) - 4) {
      card.style.top = `${(rect.top + rect.bottom) / 2 - height / 2}px`;
      card.style.left = `${side}px`;
      return;
    }
    const above = rect.top - height - 4;
    card.style.top = `${above > 4 ? above : rect.bottom + 4}px`;
    card.style.left = `${Math.max(4, Math.min(rect.left, window.innerWidth - width - 4))}px`;
  }

  // The whole change highlighted while its card shows; set after the view's update.
  highlight(id) {
    if (this.focused === id) return;
    this.focused = id;
    setTimeout(() => {
      if (this.focused !== id || this.view.isDestroyed) return;
      if (cardKey.getState(this.view.state).focus === id) return;
      this.view.dispatch(this.view.state.tr.setMeta(cardKey, { focus: id }).setMeta("addToHistory", false));
    }, 0);
  }

  destroy() {
    clearTimeout(this.timer);
    this.view.dom.removeEventListener("mousemove", this.onMove);
    this.view.dom.removeEventListener("mouseout", this.onOut);
    window.removeEventListener("scroll", this.onScroll, true);
    window.removeEventListener("resize", this.onScroll);
    this.sizes.disconnect();
    this.card.remove();
  }
}

// The author of a whole block pending from the LaTeX view (a source change), if `id`
// is one; undefined when it isn't.
function sourceAuthor(doc, id) {
  const found = sourceChanges(doc).find(({ change }) => change.id === id);
  return found ? found.change.author || "" : undefined;
}

export function changeCount(doc) {
  const ids = collectChangeRanges(doc).map((r) => r.changeId);
  return new Set([...ids, ...sourceChanges(doc).map(({ change }) => change.id)]).size;
}
