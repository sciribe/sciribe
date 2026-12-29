// Footnotes (PLAN.md §2.9, Phase 5 step 7a). A footnote is an inline node holding its
// own text; in the Word view it is a superscript number at its place in the text,
// numbered in order, and its text is edited in a small box under the number, opened
// by a click on it (or Enter when it is selected, or Insert → Footnote). The box is a
// small editor of its own whose edits are steps in the paper's document, so Undo,
// Track changes and the LaTeX view see them as any other edit. In LaTeX it is
// \footnote{…}. Inserted or deleted as a whole, it is one tracked change (a mark on the
// node); edits inside it are tracked as text.

import { Extension, Node } from "@tiptap/core";
import { baseKeymap, toggleMark } from "@tiptap/pm/commands";
import { keymap } from "@tiptap/pm/keymap";
import { EditorState, NodeSelection, Plugin, PluginKey, TextSelection } from "@tiptap/pm/state";
import { StepMap } from "@tiptap/pm/transform";
import { Decoration, DecorationSet, EditorView } from "@tiptap/pm/view";
import { renderInlineLatex } from "./latex_render.js";
import { findSection } from "./references_section.js";
import { NO_TRACK, trackInserted } from "./track_edits.js";

import { tx } from "./text.js";
const NAME = "footnote";
export const isFootnote = (node) => node?.type.name === NAME;

export const Footnote = Node.create({
  name: NAME,
  group: "inline",
  inline: true,
  atom: true,
  selectable: true,
  draggable: false,
  // Its text, citations and maths; never another footnote.
  content: "(text | latexInline)*",
  parseHTML: () => [{ tag: "span[data-footnote]", priority: 60 }],
  renderHTML: () => ["span", { "data-footnote": "" }, 0],
  renderText: () => "",
  addKeyboardShortcuts() {
    return { Enter: () => openSelectedFootnote(this.editor) };
  },
  addNodeView:
    () =>
    ({ node, editor, getPos }) =>
      new FootnoteView(node, editor, getPos),
});

class FootnoteView {
  constructor(node, editor, getPos) {
    this.node = node;
    this.editor = editor;
    this.outer = editor.view;
    this.getPos = getPos;
    this.inner = null;
    this.dom = document.createElement("span");
    this.dom.className = "sc-footnote";
    this.dom.contentEditable = "false";
    this.num = document.createElement("span");
    this.num.className = "sc-fn-num";
    this.num.title = tx("editor.footnote.footnote_click_to_edit");
    this.dom.append(this.num);
    this.num.addEventListener("mousedown", (event) => {
      event.preventDefault();
      this.select();
      this.open();
    });
    this.dom.sciribeOpen = () => {
      this.select();
      this.open();
    };
  }

  select() {
    const pos = this.getPos();
    if (typeof pos !== "number") return;
    const tr = this.outer.state.tr.setSelection(NodeSelection.create(this.outer.state.doc, pos));
    this.outer.dispatch(tr);
  }

  selectNode() {
    this.dom.classList.add("sc-fn-selected");
  }

  deselectNode() {
    this.dom.classList.remove("sc-fn-selected");
    this.close();
  }

  // The box under the number, with the footnote's text to edit.
  open() {
    if (this.inner) {
      this.inner.focus();
      return;
    }
    const box = document.createElement("span");
    box.className = "sc-fn-box";
    const head = document.createElement("span");
    head.className = "sc-fn-head";
    head.textContent = tx("editor.footnote.footnote");
    box.append(head);
    this.box = box;
    this.dom.append(box);
    const undo = (cmd) => () => {
      this.editor.commands[cmd]();
      return true;
    };
    this.inner = new EditorView(box, {
      state: EditorState.create({
        doc: this.node,
        plugins: [
          keymap({
            "Mod-z": undo("undo"),
            "Mod-Shift-z": undo("redo"),
            "Mod-y": undo("redo"),
            "Mod-b": toggleMark(this.node.type.schema.marks.bold),
            "Mod-i": toggleMark(this.node.type.schema.marks.italic),
            Enter: () => this.leave(),
            Escape: () => this.leave(),
            "Shift-Enter": () => true, // no line breaks in a footnote
          }),
          keymap(baseKeymap),
        ],
      }),
      dispatchTransaction: (tr) => this.dispatchInner(tr),
      nodeViews: { latexInline: (n) => ({ dom: inlinePiece(n) }) },
      handleDOMEvents: {
        mousedown: () => {
          // A click in the box: the outer editor keeps the footnote selected.
          if (this.outer.hasFocus()) this.inner.focus();
          return false;
        },
        blur: (view, event) => {
          if (!this.box?.contains(event.relatedTarget)) setTimeout(() => this.closeIfIdle(), 0);
          return false;
        },
      },
    });
    const at = this.inner.state.doc.content.size;
    this.inner.dispatch(this.inner.state.tr.setSelection(TextSelection.create(this.inner.state.doc, at)).setMeta("fromOutside", true));
    this.inner.focus();
  }

  closeIfIdle() {
    if (!this.inner || this.inner.hasFocus()) return;
    this.close();
  }

  close() {
    if (!this.inner) return;
    this.inner.destroy();
    this.inner = null;
    this.box?.remove();
    this.box = null;
  }

  // Enter or Escape: back to the text, the cursor after the footnote.
  leave() {
    const pos = this.getPos();
    this.close();
    if (typeof pos !== "number") return true;
    const state = this.outer.state;
    const after = Math.min(pos + this.node.nodeSize, state.doc.content.size);
    this.outer.dispatch(state.tr.setSelection(TextSelection.create(state.doc, after)));
    this.outer.focus();
    return true;
  }

  // An edit in the box: applied there, and its steps applied to the paper at the
  // footnote's place (where Track changes marks them).
  dispatchInner(tr) {
    const { state, transactions } = this.inner.state.applyTransaction(tr);
    this.inner.updateState(state);
    if (tr.getMeta("fromOutside")) return;
    const pos = this.getPos();
    if (typeof pos !== "number") return;
    const outerTr = this.outer.state.tr;
    const offset = StepMap.offset(pos + 1);
    for (const t of transactions) for (const step of t.steps) outerTr.step(step.map(offset));
    if (outerTr.docChanged) this.outer.dispatch(outerTr);
  }

  update(node) {
    if (node.type !== this.node.type) return false;
    this.node = node;
    if (this.inner) {
      // The paper changed it (Track changes marking an edit, Undo): the box follows.
      const state = this.inner.state;
      const start = node.content.findDiffStart(state.doc.content);
      if (start != null) {
        let { a: endA, b: endB } = node.content.findDiffEnd(state.doc.content);
        const overlap = start - Math.min(endA, endB);
        if (overlap > 0) {
          endA += overlap;
          endB += overlap;
        }
        this.inner.dispatch(state.tr.replace(start, endB, node.slice(start, endA)).setMeta("fromOutside", true));
      }
    }
    return true;
  }

  stopEvent(event) {
    return !!this.box?.contains(event.target);
  }

  ignoreMutation() {
    return true;
  }

  destroy() {
    this.close();
  }
}

// A citation or maths inside a footnote's box: shown as in the text, not edited here.
function inlinePiece(node) {
  const dom = document.createElement("span");
  dom.className = "sc-latex-inline";
  dom.contentEditable = "false";
  dom.title = node.attrs.source;
  if (/^\\[A-Za-z]*cite/.test(node.attrs.source) || /^\\[A-Za-z]*ref\{/.test(node.attrs.source)) dom.textContent = node.attrs.source;
  else dom.append(renderInlineLatex(node.attrs.source));
  return dom;
}

// Insert → Footnote, the toolbar's button and ⌥⌘F: a footnote after the cursor (or the
// selection), its box open to type in. Tracked as a whole when Track changes is on.
export function insertFootnote(editor) {
  const { state } = editor;
  const { $to } = state.selection;
  const type = state.schema.nodes[NAME];
  if (!$to.parent.inlineContent || !$to.parent.canReplaceWith($to.index(), $to.index(), type)) return false;
  const at = $to.pos;
  const tr = state.tr.insert(at, type.create());
  tr.setMeta(NO_TRACK, true);
  trackInserted(editor, tr);
  tr.setSelection(NodeSelection.create(tr.doc, at)).scrollIntoView();
  editor.view.dispatch(tr);
  editor.view.focus();
  // Once the key or click that asked for it is done with.
  setTimeout(() => editor.view.nodeDOM(at)?.sciribeOpen?.(), 0);
  return true;
}

// Enter on a selected footnote opens its box.
export function openSelectedFootnote(editor) {
  const sel = editor.state.selection;
  if (!(sel instanceof NodeSelection) || !isFootnote(sel.node)) return false;
  setTimeout(() => editor.view.nodeDOM(sel.from)?.sciribeOpen?.(), 0);
  return true;
}

// The footnotes' numbers as the paper prints them, by position: in order, one pending
// deletion left out (as the Word view's numbers and the PDF do).
export function footnoteNumbers(doc) {
  const out = new Map();
  let n = 0;
  doc.descendants((node, pos) => {
    if (!isFootnote(node)) return !node.isTextblock || node.inlineContent;
    if (!node.marks.some((m) => m.type.name === "deletion")) out.set(pos, ++n);
    return false;
  });
  return out;
}

// The footnotes by number, the nodes themselves.
export function footnotesByNumber(doc) {
  const out = new Map();
  for (const [pos, n] of footnoteNumbers(doc)) out.set(n, doc.nodeAt(pos));
  return out;
}

// The list of footnotes at the end of the Word view (step 7a-2), before the References
// section: read only, each its number and text (pending changes coloured as in the
// text); a click goes to its number and opens its box. None, no list.
const listKey = new PluginKey("sciribeFootnoteList");

export const FootnoteList = Extension.create({
  name: "footnoteList",
  addProseMirrorPlugins() {
    const editor = this.editor;
    return [
      new Plugin({
        key: listKey,
        props: {
          decorations(state) {
            const notes = [];
            const numbers = footnoteNumbers(state.doc);
            state.doc.descendants((node, pos) => {
              if (isFootnote(node)) {
                notes.push({ pos, node, number: numbers.get(pos) || null });
                return false;
              }
              return !node.isTextblock || node.inlineContent;
            });
            if (!notes.length) return DecorationSet.empty;
            const refs = findSection(state.doc);
            const at = refs ? refs.pos : state.doc.content.size;
            const key = `fn:${notes.map((n) => `${n.number}|${n.node.marks.map((m) => m.type.name).join()}|${JSON.stringify(n.node.content.toJSON())}`).join("/")}`;
            const widget = Decoration.widget(at, () => listDOM(editor, notes), { key, side: -1, ignoreSelection: true, stopEvent: () => true });
            return DecorationSet.create(state.doc, [widget]);
          },
        },
      }),
    ];
  },
});

function listDOM(editor, notes) {
  const dom = document.createElement("div");
  dom.className = "sc-fn-list";
  dom.contentEditable = "false";
  const head = document.createElement("div");
  head.className = "sc-fn-list-head";
  head.textContent = tx("editor.footnote.footnotes");
  dom.append(head);
  for (const { pos, node, number } of notes) {
    const row = document.createElement("div");
    row.className = "sc-fn-row";
    const change = node.marks.find((m) => m.type.name === "insertion" || m.type.name === "deletion");
    if (change) row.classList.add(change.type.name === "insertion" ? "sc-fn-row-ins" : "sc-fn-row-del");
    const num = document.createElement("span");
    num.className = "sc-fn-row-num";
    num.textContent = number ? String(number) : "∗";
    const text = document.createElement("span");
    text.className = "sc-fn-row-text";
    node.forEach((child) => {
      const mark = child.marks.find((m) => m.type.name === "insertion" || m.type.name === "deletion");
      const part = document.createElement(mark ? (mark.type.name === "insertion" ? "ins" : "del") : "span");
      if (mark) part.className = mark.type.name === "insertion" ? "sc-ins" : "sc-del";
      if (child.isText) part.textContent = child.text;
      else part.append(renderInlineLatex(child.attrs.source));
      if (child.marks.some((m) => m.type.name === "bold")) part.style.fontWeight = "600";
      if (child.marks.some((m) => m.type.name === "italic")) part.style.fontStyle = "italic";
      text.append(part);
    });
    if (!node.content.size) text.append(Object.assign(document.createElement("span"), { className: "sc-fn-row-empty", textContent: "(empty)" }));
    row.append(num, text);
    row.title = tx("editor.footnote.go_to_this_footnote");
    row.addEventListener("mousedown", (event) => event.preventDefault());
    row.addEventListener("click", () => {
      const current = footnotePositions(editor.state.doc)[notes.findIndex((n) => n.pos === pos)];
      if (current == null) return;
      editor.commands.setNodeSelection(current);
      editor.view.nodeDOM(current)?.scrollIntoView?.({ block: "center", behavior: "smooth" });
      setTimeout(() => editor.view.nodeDOM(current)?.sciribeOpen?.(), 0);
    });
    dom.append(row);
  }
  return dom;
}

function footnotePositions(doc) {
  const out = [];
  doc.descendants((node, pos) => {
    if (isFootnote(node)) {
      out.push(pos);
      return false;
    }
    return !node.isTextblock || node.inlineContent;
  });
  return out;
}
