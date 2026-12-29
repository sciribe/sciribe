// The Word view: one column of rich text in the template's font, with page
// breaks taken from the PDF (PLAN.md §2.3).

import { Editor, Extension, Mark, Node } from "@tiptap/core";
import Blockquote from "@tiptap/extension-blockquote";
import Bold from "@tiptap/extension-bold";
import HardBreak from "@tiptap/extension-hard-break";
import Italic from "@tiptap/extension-italic";
import Strike from "@tiptap/extension-strike";
import Underline from "@tiptap/extension-underline";
import { Plugin, PluginKey } from "@tiptap/pm/state";
import StarterKit from "@tiptap/starter-kit";
import { findAction, MAC } from "./shortcuts.js";
import { applyColour, Highlight, setPalette, TextColor } from "./colours.js";
import { PageBreaks, setPageBreaks } from "./page_breaks.js";
import { applyPending, beginPending, cancelPending, insertPending, pendingRange, PendingRanges, readCursorParagraph, readSelection } from "./pending.js";
import { createAskBox, tiptapAskHost } from "./ask_box.js";
import { createFieldAI } from "./field_ai.js";
import {
  authorTag,
  changeCount,
  changeSpans,
  DECIDED,
  Deletion,
  Insertion,
  smallButton,
  TrackedChanges,
} from "./tracked_changes.js";
import { AnswerPassage, CommentMark, createComments } from "./comments.js";
import { aiCitations } from "./ai_citations.js";
import { NO_TRACK, setTracking, TrackEdits } from "./track_edits.js";
import { createContextMenu, latexTarget, pastePlain, runEdit, wordTarget } from "./context_menu.js";
import { quotesPlugin } from "./quotes.js";
import { attachLatexSpell, attachWordSpell, setPersonalWords } from "./spell.js";
import { createSelectionToolbar, tiptapHost } from "./selection_toolbar.js";
import { documentStats } from "./stats.js";
import {
  FieldDocument,
  FieldKeys,
  FieldLabel,
  fieldDecorations,
  fieldNodes,
  inField,
  keywordChips,
  setAuthors,
  ensureField,
  showToast,
} from "./fields.js";
import { injectStyles } from "./styles.js";
import { chartOf, Figure, insertFigures, replaceChart, setFigureStyle } from "./figure.js";
import { SciCell, SciHeader, SciRow, SciTable, TableCaption, TableFigure, createTablePicker, emptyTableLatex, insertTable, setTableStyle } from "./tables.js";
import { attachLatexImages } from "./latex_images.js";
import { attachMathKeyboard } from "./latex_keyboard.js";
import { createXrefPicker, insertLatexXref, insertWordXref, latexTargets, nameRewrite, parseXref, rewriteRefs, wordTargets, xrefLabel } from "./xref.js";
import { attachLatexAI } from "./latex_ai.js";
import { renderInlineLatex, renderLatex } from "./latex_render.js";
import { Statement, insertStatement, restyleStatements, setStatementStyle } from "./statements.js";
import { algorithmBox, insertAlgorithm, isAlgorithm } from "./algorithms.js";
import { assetsTab } from "./assets_tab.js";
import { openChartDialog } from "./chart_dialog.js";
import { EquationKeys, bodyOf, equationBox, insertEquation, isEquation, setEquationSource, toggleLineNumber, wholeInsertion } from "./equations.js";
import { attachLatexChanges } from "./latex_changes.js";
import { attachLatexComments } from "./latex_comments.js";
import { attachCiteCompletion } from "./latex_cite.js";
import { createCitations, describe, parseCite } from "./citations.js";
import { createCitePicker, insertCitation, latexCitation } from "./cite_picker.js";
import { findSection, REFRESH, referencesSection } from "./references_section.js";
import { attachLatexFields } from "./latex_fields.js";
import { attachLatexCharts } from "./latex_charts.js";
import { Footnote, FootnoteList, insertFootnote } from "./footnote.js";
import { insertLatexLink, LinkMark, openLinkBox } from "./link.js";
import { createOutline } from "./outline.js";
import { addReviewSection, beginReviewText, changesPending, resetReviewSection, reviewData, reviewEntry, setReviewSection } from "./review_entry.js";
import { chipsCiting, latexCitesOf, latexRemoval, latexRenaming, nextAfter, usesInDoc, usesInLatex, withKeysRenamed, withoutKey } from "./cite_uses.js";
import { goneItems, latexRefLog, logDiff, logEntry, OWN_LOG } from "./ref_log.js";
import { closeHistory } from "@tiptap/pm/history";
import { attachCiteLinks, attachStyleNote } from "./latex_cite_links.js";
import { attachPreambleFold } from "./latex_fold.js";
import {
  setLatexAlign,
  setLatexColour,
  setLatexHeading,
  toggleLatexList,
  toggleLatexMark,
  toggleLatexQuotation,
} from "./latex_format.js";

import { tx } from "./text.js";
const BLOCK_TYPES = [
  "paragraph",
  "heading",
  "latexBlock",
  "bulletList",
  "orderedList",
  "blockquote",
  "pageBreak",
  "columnBreak",
  "title",
  "authors",
  "abstract",
  "keywords",
  "references",
  "figure",
  "tableFigure",
  "statement",
];

function newId() {
  return "b" + Math.random().toString(36).slice(2, 10);
}

// Every top-level block carries a stable id, so Python can sync the Word and
// LaTeX views block by block (PLAN.md §6.3). Splitting a paragraph copies its
// id, so duplicates and missing ids are fixed after each change.
// A heading's section role as chosen in the outline (step 11); null: detected.
const HeadingRole = Extension.create({
  name: "headingRole",
  addGlobalAttributes: () => [
    {
      types: ["heading"],
      attributes: {
        role: {
          default: null,
          parseHTML: (el) => el.getAttribute("data-role"),
          renderHTML: (attrs) => (attrs.role ? { "data-role": attrs.role } : {}),
        },
        // It last held the Literature review role (step 9): still a candidate.
        lastReview: { default: null, parseHTML: () => null, renderHTML: () => ({}) },
        // Its \label, given when it is first referred to (Phase 5 step 2a).
        key: { default: null, parseHTML: (el) => el.getAttribute("data-key"), renderHTML: (a) => (a.key ? { "data-key": a.key } : {}) },
      },
    },
  ],
});

const BlockIds = Extension.create({
  name: "blockIds",
  addGlobalAttributes: () => [
    {
      types: BLOCK_TYPES,
      attributes: {
        id: {
          default: null,
          parseHTML: (el) => el.getAttribute("data-id"),
          renderHTML: (attrs) => (attrs.id ? { "data-id": attrs.id } : {}),
        },
      },
    },
  ],
  addProseMirrorPlugins: () => [
    new Plugin({
      key: new PluginKey("sciribeBlockIds"),
      appendTransaction(transactions, _old, state) {
        if (!transactions.some((t) => t.docChanged)) return null;
        const seen = new Set();
        let tr = null;
        state.doc.forEach((node, pos) => {
          if (!BLOCK_TYPES.includes(node.type.name)) return;
          const id = node.attrs.id;
          if (!id || seen.has(id)) {
            tr = tr || state.tr;
            const fresh = newId();
            tr.setNodeMarkup(pos, undefined, { ...node.attrs, id: fresh });
            seen.add(fresh);
          } else {
            seen.add(id);
          }
        });
        // A new paragraph's id must not drop the formatting being typed (bold on).
        if (tr && state.storedMarks) tr.setStoredMarks(state.storedMarks);
        return tr ? tr.setMeta("addToHistory", false) : null;
      },
    }),
  ],
});

// Manual alignment of paragraphs and lists (PLAN.md §2.2). null follows the
// template, whose alignment comes in as CSS variables (see styles.js).
const ALIGNABLE = ["paragraph", "bulletList", "orderedList"];
const Alignment = Extension.create({
  name: "sciribeAlignment",
  addGlobalAttributes: () => [
    {
      types: ALIGNABLE,
      attributes: {
        align: {
          default: null,
          parseHTML: (el) => el.getAttribute("data-align"),
          renderHTML: (attrs) => (attrs.align ? { "data-align": attrs.align } : {}),
        },
      },
    },
  ],
});

// Align the paragraphs and lists the selection touches; headings are left to
// the template. Returns how many blocks changed and whether headings were skipped.
function setAlign(editor, value) {
  const { state } = editor;
  const { from, to } = state.selection;
  const tr = state.tr;
  let changed = 0;
  let headings = 0;
  state.doc.nodesBetween(from, to, (node, pos) => {
    if (ALIGNABLE.includes(node.type.name)) {
      if (node.attrs.align !== value) tr.setNodeMarkup(pos, undefined, { ...node.attrs, align: value });
      changed++;
    } else if (["heading", "blockquote", "title", "abstract", "keywords"].includes(node.type.name)) {
      headings++; // headings, quotations and the fields follow the template
    }
    return false; // top-level blocks only
  });
  if (tr.docChanged) editor.view.dispatch(tr);
  editor.commands.focus();
  return { changed, headings };
}

// A manual page break (PLAN.md §2.3): the next text starts a new page.
// ⌘↵ / Ctrl+Enter inserts one by default, as in Word.
const PageBreak = Node.create({
  name: "pageBreak",
  group: "block",
  atom: true,
  selectable: true,
  parseHTML: () => [{ tag: "div[data-page-break]" }],
  renderHTML: ({ HTMLAttributes }) => ["div", { ...HTMLAttributes, "data-page-break": "" }],
  addNodeView: () => () => {
    const dom = document.createElement("div");
    dom.className = "sc-page-break";
    dom.contentEditable = "false";
    const label = document.createElement("span");
    label.textContent = tx("editor.word_editor.page_break");
    dom.appendChild(label);
    return { dom };
  },
  addCommands: () => ({
    insertPageBreak:
      () =>
      ({ chain }) =>
        chain().insertContent([{ type: "pageBreak" }, { type: "paragraph" }]).run(),
  }),
});

// A column break (Phase 5 step 7c): the next text starts at the top of the next
// column (\newpage in two-column LaTeX); ⇧⌘↵ by default, as in Word.
const ColumnBreak = Node.create({
  name: "columnBreak",
  group: "block",
  atom: true,
  selectable: true,
  parseHTML: () => [{ tag: "div[data-column-break]" }],
  renderHTML: ({ HTMLAttributes }) => ["div", { ...HTMLAttributes, "data-column-break": "" }],
  addNodeView: () => () => {
    const dom = document.createElement("div");
    dom.className = "sc-page-break sc-column-break";
    dom.contentEditable = "false";
    const label = document.createElement("span");
    label.textContent = tx("editor.word_editor.column_break");
    dom.appendChild(label);
    return { dom };
  },
  addCommands: () => ({
    insertColumnBreak:
      () =>
      ({ chain }) =>
        chain().insertContent([{ type: "columnBreak" }, { type: "paragraph" }]).run(),
  }),
});

// Subscript and superscript (\textsubscript, \textsuperscript): text is one or
// the other, never both.
const scriptMark = (name, tag) =>
  Mark.create({
    name,
    excludes: "subscript superscript",
    parseHTML: () => [{ tag }],
    renderHTML: ({ HTMLAttributes }) => [tag, HTMLAttributes, 0],
  });
const Subscript = scriptMark("subscript", "sub");
const Superscript = scriptMark("superscript", "sup");

// Marks whose keys come from the user's shortcuts, not TipTap's own.
const noKeys = { addKeyboardShortcuts: () => ({}) };

// A block quotation (PLAN.md §2.2): paragraphs only, so it maps to LaTeX's quote
// environment. Its key comes from the user's shortcuts; typing "> " does nothing
// special (it would turn "> 5 participants" into a quote).
const Quotation = Blockquote.extend({
  content: "paragraph+",
  addKeyboardShortcuts: () => ({}),
  addInputRules: () => [],
});

// Shift+Enter is a line break; Mod+Enter is left to the page break.
const LineBreak = HardBreak.extend({
  addKeyboardShortcuts() {
    return { "Shift-Enter": () => this.editor.commands.setHardBreak() };
  },
});

// The Word view's shortcuts (PLAN.md §2.5), from keybindings.yaml; they can
// change while the editor is open.
const EDITOR_COMMANDS = {
  "format.bold": (e) => e.chain().focus().toggleMark("bold").run(),
  "format.italic": (e) => e.chain().focus().toggleMark("italic").run(),
  "format.underline": (e) => e.chain().focus().toggleMark("underline").run(),
  "format.strike": (e) => e.chain().focus().toggleMark("strike").run(),
  "format.subscript": (e) => e.chain().focus().toggleMark("subscript").run(),
  "format.superscript": (e) => e.chain().focus().toggleMark("superscript").run(),
  "insert.page_break": (e) => e.chain().focus().insertPageBreak().run(),
  "insert.column_break": (e) => e.chain().focus().insertColumnBreak().run(),
  "format.quotation": (e) => toggleQuotation(e),
  "ai.ask": (e) => e.sciribeAsk?.open(),
  "review.previous_change": (e) => goToChange(e, -1),
  "review.next_change": (e) => goToChange(e, 1),
  "review.accept_change": (e) => decideAndGoOn(e, true),
  "review.reject_change": (e) => decideAndGoOn(e, false),
  "review.new_comment": (e) => e.sciribeComments?.startOrAsk(),
  "insert.citation": (e) => e.sciribePickCitation?.(),
  "insert.footnote": (e) => insertFootnote(e),
  "insert.link": (e) => openLinkBox(e),
  "edit.paste_plain": (e) => e.sciribePastePlain?.(),
};

// Review → Previous / Next change (PLAN.md §2.4): the change before or after the
// cursor is selected and scrolled into view, its ✓ / ✗ at its end; at either end of
// the paper it goes round. False when there is none.
function goToChange(editor, direction) {
  const spans = changeSpans(editor.state.doc);
  if (!spans.length) return false;
  const { from, to } = editor.state.selection;
  const next =
    direction > 0
      ? spans.find((s) => s.from >= to && !(s.from === from && s.to === to)) || spans[0]
      : [...spans].reverse().find((s) => s.to <= from && !(s.from === from && s.to === to)) || spans.at(-1);
  editor.chain().focus().setTextSelection({ from: next.from, to: next.to }).scrollIntoView().run();
  return true;
}

// Review → Accept change / Reject change (decided 2026-12-28): the change at the cursor,
// then the next one selected, so a run of changes is gone through by key. False when the
// cursor is in none.
function decideAndGoOn(editor, accept) {
  const id = changeAtCursor(editor);
  if (!id) return false;
  if (!(accept ? editor.commands.acceptChange(id) : editor.commands.rejectChange(id))) return false;
  goToChange(editor, 1);
  return true;
}

// The same in the LaTeX view.
function latexDecideAndGoOn(view, accept) {
  const id = view?.sciribeChanges?.atCursor();
  if (!id || !view.sciribeChanges.decide([id], accept)) return false;
  view.sciribeChanges.goTo(1);
  return true;
}

// The tracked change the cursor (or the selection) is in, or null (P2).
function changeAtCursor(editor) {
  const { from, to } = editor.state.selection;
  const span = changeSpans(editor.state.doc).find((s) => s.from <= from && to <= s.to);
  return span ? span.changeId : null;
}

// Turn the paragraphs at the cursor into a quotation, or back. Headings and lists
// can't be quoted; the command then does nothing.
function toggleQuotation(editor) {
  return editor.chain().focus().toggleBlockquote().run();
}
// The same shortcuts in the LaTeX view's editor (CodeMirror), where they make sense.
const LATEX_COMMANDS = {
  "review.new_comment": (view) => view.sciribeStartComment?.(), // step 8a-2b
  "format.bold": (view) => toggleLatexMark(view, "bold"),
  "format.italic": (view) => toggleLatexMark(view, "italic"),
  "format.underline": (view) => toggleLatexMark(view, "underline"),
  "format.strike": (view) => toggleLatexMark(view, "strike"),
  "format.subscript": (view) => toggleLatexMark(view, "subscript"),
  "format.superscript": (view) => toggleLatexMark(view, "superscript"),
  "insert.page_break": (view) =>
    view.dispatch(view.state.replaceSelection("\n\n\\clearpage\n\n"), { scrollIntoView: true }),
  "insert.column_break": (view) =>
    view.dispatch(view.state.replaceSelection("\n\n\\newpage\n\n"), { scrollIntoView: true }),
  // The paragraphs at the cursor in a quote environment, or out of one.
  "format.quotation": (view) => toggleLatexQuotation(view),
  "ai.ask": (view) => view.sciribeAsk?.open(),
  "review.previous_change": (view) => view.sciribeChanges?.goTo(-1),
  "review.next_change": (view) => view.sciribeChanges?.goTo(1),
  "review.accept_change": (view) => latexDecideAndGoOn(view, true),
  "review.reject_change": (view) => latexDecideAndGoOn(view, false),
  "insert.citation": (view) => view.sciribePickCitation?.(),
  // \footnote{} at the cursor (after the selection), the cursor inside its braces.
  "insert.footnote": (view) => {
    const at = view.state.selection.main.to;
    view.dispatch({ changes: { from: at, insert: "\\footnote{}" }, selection: { anchor: at + 10 }, scrollIntoView: true, userEvent: "input" });
  },
  "insert.link": (view) => insertLatexLink(view), // step 8
  "edit.paste_plain": (view) => view.sciribePastePlain?.(),
};
// Run them before CodeMirror's own keys (⌘↵ there would add a blank line).
function latexShortcuts(view, holder) {
  const onKey = (event) => {
    // Only for the source: a comment card's box beside it keeps its keys (⌘Enter posts).
    if (!view.contentDOM.contains(event.target)) return;
    const action = findAction(event, holder.bindings);
    if (!action || !LATEX_COMMANDS[action]) return;
    event.preventDefault();
    event.stopPropagation();
    LATEX_COMMANDS[action](view);
  };
  view.dom.addEventListener("keydown", onKey, true);
  return () => view.dom.removeEventListener("keydown", onKey, true);
}
function editorShortcuts(holder) {
  return Extension.create({
    name: "sciribeShortcuts",
    priority: 1100, // ahead of TipTap's own keymaps
    addProseMirrorPlugins() {
      const editor = this.editor;
      return [
        new Plugin({
          key: new PluginKey("sciribeShortcuts"),
          props: {
            handleKeyDown(_view, event) {
              const action = findAction(event, holder.bindings);
              if (!action || !EDITOR_COMMANDS[action]) return false;
              EDITOR_COMMANDS[action](editor);
              return true;
            },
          },
        }),
      ];
    },
  });
}

// Shift+Enter is a line break (\\ in LaTeX), except in headings: a heading's
// title is one line in LaTeX, so there it does nothing.
const NoBreakInHeadings = Extension.create({
  name: "noBreakInHeadings",
  priority: 1000,
  addKeyboardShortcuts() {
    return { "Shift-Enter": () => this.editor.isActive("heading") };
  },
});

// An inline LaTeX piece in the text (step 10b-3): \cite{…}, $…$ and the like, kept
// as written, shown as one unit (maths typeset), edited in the LaTeX view.
const LatexInline = Node.create({
  name: "latexInline",
  group: "inline",
  inline: true,
  atom: true,
  selectable: true,
  addAttributes: () => ({
    source: {
      default: "",
      parseHTML: (el) => el.getAttribute("data-latex-inline") || "",
      renderHTML: (attrs) => ({ "data-latex-inline": attrs.source }),
    },
  }),
  parseHTML: () => [{ tag: "span[data-latex-inline]" }],
  renderHTML: ({ HTMLAttributes }) => ["span", HTMLAttributes],
  renderText: ({ node }) => node.attrs.source,
  addNodeView:
    () =>
    ({ node, editor, getPos }) => {
      const dom = document.createElement("span");
      dom.className = "sc-latex-inline";
      dom.contentEditable = "false";
      dom.title = tx("editor.word_editor.double_click_to_edit_in", { source: node.attrs.source });
      // A citation is a chip in the paper's style (step 1b), drawn by the next refresh.
      if (parseCite(node.attrs.source)) {
        dom.append(Object.assign(document.createElement("span"), { className: "sc-cite", textContent: "[…]" }));
        editor.sciribeCitations?.refreshSoon();
        // A click shows its papers in the References tab (step 4).
        dom.addEventListener("click", () => {
          const keys = parseCite(node.attrs.source)?.keys || [];
          dom.dispatchEvent(new CustomEvent("sciribe-show-references", { bubbles: true, detail: keys }));
        });
      } else if (parseXref(node.attrs.source)) {
        // A cross-reference (Phase 5 step 2a): the name and the target's number now.
        dom.append(Object.assign(document.createElement("span"), { className: "sc-xref", textContent: "…" }));
        editor.sciribeXrefs?.refreshSoon();
        dom.addEventListener("click", () => editor.sciribeXrefs?.goTo(parseXref(node.attrs.source).key));
      } else dom.append(renderInlineLatex(node.attrs.source));
      // A double-click opens the LaTeX view with this piece selected: its block, and
      // which of the block's pieces with the same source it is (deleted ones aren't
      // in the LaTeX text).
      dom.addEventListener("dblclick", (event) => {
        event.preventDefault();
        const pos = getPos();
        if (typeof pos !== "number") return;
        const $pos = editor.state.doc.resolve(pos);
        if ($pos.depth < 1) return;
        const block = $pos.node(1);
        const start = $pos.start(1);
        let index = 0;
        block.descendants((child, offset) => {
          if (start + offset >= pos) return false;
          const deleted = child.marks.some((m) => m.type.name === "deletion");
          if (child.type.name === "latexInline" && child.attrs.source === node.attrs.source && !deleted) index++;
          return true;
        });
        const detail = { id: block.attrs.id, source: node.attrs.source, index };
        dom.dispatchEvent(new CustomEvent("sciribe-open-latex", { bubbles: true, detail }));
      });
      return { dom };
    },
});

// LaTeX that has no Word-view equivalent, kept unchanged (PLAN.md §5). Its pending
// changes (step 10b) show in it as in the text: green, struck through, ✓ / ✕.
const LatexBlock = Node.create({
  name: "latexBlock",
  group: "block",
  atom: true,
  selectable: true,
  addAttributes: () => ({
    source: {
      default: "",
      parseHTML: (el) => el.getAttribute("data-latex") || "",
      renderHTML: (attrs) => ({ "data-latex": attrs.source }),
    },
    changes: {
      default: [],
      parseHTML: (el) => JSON.parse(el.getAttribute("data-changes") || "[]"),
      renderHTML: (attrs) => (attrs.changes?.length ? { "data-changes": JSON.stringify(attrs.changes) } : {}),
    },
  }),
  parseHTML: () => [{ tag: "div[data-latex]" }],
  renderHTML: ({ HTMLAttributes }) => ["div", HTMLAttributes],
  addNodeView:
    () =>
    ({ node, editor, getPos }) => {
      const dom = document.createElement("div");
      const shown = document.createElement("div");
      shown.className = "sc-latex-shown";
      // An equation (step 4a-1) is edited here, in a box under it; anything else in the
      // LaTeX view: a double-click opens it there, at this block.
      const box = equationBox(editor, getPos);
      // An algorithm (step 4c-1): its box under it, as an equation's.
      const algBox = algorithmBox(editor, getPos);
      let blockId = node.attrs.id;
      let equation = false;
      let algorithm = false;
      dom.addEventListener("dblclick", (event) => {
        if (equation || algorithm) return;
        event.preventDefault();
        dom.dispatchEvent(new CustomEvent("sciribe-open-latex", { bubbles: true, detail: blockId }));
      });
      // A click on an equation selects it and opens its box (Delete removes it, Enter
      // or a click in the box edits it). A click on a line's number turns it off for
      // that line, or on again (step 4a-5).
      let source = node.attrs.source;
      dom.addEventListener("click", (event) => {
        const tag = event.target.closest?.(".sc-eqno, .sc-eqno-off");
        if (!tag || !equation || !shown.contains(tag)) return;
        const k = [...shown.querySelectorAll(".sc-eqno, .sc-eqno-off")].indexOf(tag);
        const next = toggleLineNumber(source, k);
        const pos = getPos();
        if (next && typeof pos === "number") setEquationSource(editor, pos, next);
      });
      // Equations and code are drawn as in the paper, any pending change's source under
      // them; anything else is shown as source in a grey card.
      const draw = (current) => {
        blockId = current.attrs.id;
        source = current.attrs.source;
        const { changes = [] } = current.attrs;
        // Deleted as a whole (Track changes on, step 4a-1): drawn struck, not numbered.
        const gone = !source.trim() && changes.length > 0 && changes.every((c) => c.kind === "deletion");
        const deletedText = gone ? changes.map((c) => c.text).join("") : "";
        equation = !gone && isEquation(source);
        algorithm = !gone && isAlgorithm(source);
        const rendered = renderLatex(gone ? deletedText : source, { numbers: equation });
        const pending = changes.length > 0;
        const pre = document.createElement("pre");
        pre.replaceChildren(...latexBlockContent(current.attrs, editor));
        if (equation) box.show(current);
        if (algorithm) algBox.show(current);
        algBox.dom.hidden = !algorithm;
        if (rendered || equation || algorithm) {
          dom.className = `sc-latex-render${pending ? " sc-render-pending" : ""}${gone ? " sc-block-del" : ""}${equation ? " sc-equation" : ""}${algorithm ? " sc-algorithm" : ""}`;
          // The same words as the grey card's, shown when the block is pointed at or
          // selected, so the page stays as the paper looks.
          const tag = document.createElement("div");
          tag.className = "sc-render-tag";
          tag.textContent = equation ? tx("editor.word_editor.equation_click_then_enter_to") : algorithm ? tx("editor.word_editor.algorithm_click_then_enter_to") : tx("editor.word_editor.double_click_to_edit_in_2", { what: rendered.what });
          pre.className = "sc-render-source";
          // An equation KaTeX can't read yet (being typed): its source, the box says why.
          let body = rendered?.node;
          if (!body) {
            body = document.createElement("pre");
            body.className = "sc-render-source sc-eq-unread";
            body.textContent = (algorithm ? source : bodyOf(source)) || " ";
          } else if (equation && !bodyOf(source).trim()) {
            body.classList.add("sc-eq-empty");
          }
          // A block that is new or gone as a whole shows only its tag and ✓ / ✕: its
          // source under it would repeat it. Part of a block changed: the source, marked.
          const under = !pending ? [] : wholeInsertion(current.attrs) || gone ? [changeButtons(current.attrs, editor)] : [pre];
          shown.replaceChildren(tag, body, ...under);
          box.dom.hidden = !equation;
          return;
        }
        dom.className = "sc-latex-block";
        const label = document.createElement("div");
        label.className = "sc-latex-label";
        label.textContent = tx("editor.word_editor.latex_block_double_click_to");
        shown.replaceChildren(label, pre);
        box.dom.hidden = true;
      };
      // The box stays in place across redraws, so typing in it keeps its focus.
      dom.append(shown, box.dom, algBox.dom);
      draw(node);
      return {
        dom,
        update(next) {
          if (next.type.name !== "latexBlock") return false;
          draw(next);
          return true;
        },
        selectNode() {
          dom.classList.add("ProseMirror-selectednode");
          if (equation) box.open();
          if (algorithm) algBox.open();
        },
        deselectNode() {
          dom.classList.remove("ProseMirror-selectednode");
          if (!box.dom.contains(document.activeElement)) box.close(false);
          if (!algBox.dom.contains(document.activeElement)) algBox.close(false);
        },
        // The box is the equation's own: the editor leaves its events and changes alone.
        stopEvent: (event) => box.dom.contains(event.target) || algBox.dom.contains(event.target),
        ignoreMutation: () => true,
      };
    },
});

// Each change's tag and ✓ / ✕, in a row of their own.
function changeButtons({ changes = [] }, editor) {
  const row = document.createElement("div");
  row.className = "sc-render-buttons";
  for (const id of new Set(changes.map((c) => c.id))) {
    const author = changes.find((c) => c.id === id)?.author || "AI";
    const box = document.createElement("span");
    box.className = "sc-change-buttons";
    box.append(
      authorTag(author),
      smallButton("icon:checkmark", "sc-ok", tx("editor.word_editor.accept_the_change_by", { author }), () => editor.commands.acceptChange(id)),
      smallButton("icon:dismiss", "sc-no", tx("editor.word_editor.reject_the_change_by", { author }), () => editor.commands.rejectChange(id)),
    );
    row.append(box);
  }
  return row;
}

// The source with its changes marked, and each change's tag and ✓ / ✕ after it.
function latexBlockContent({ source, changes = [] }, editor) {
  if (!changes.length) return [document.createTextNode(source)];
  const out = [];
  const last = new Map(); // change id -> where its buttons go
  for (const c of changes) last.set(c.id, Math.max(last.get(c.id) ?? 0, c.kind === "insertion" ? c.to : c.from));
  const cuts = new Set([0, source.length]);
  for (const c of changes) {
    cuts.add(c.from);
    cuts.add(c.to);
  }
  for (const at of last.values()) cuts.add(at);
  const points = [...cuts].sort((a, b) => a - b);
  const extras = (at) => {
    for (const c of changes) {
      if (c.kind !== "deletion" || c.from !== at) continue;
      const del = Object.assign(document.createElement("span"), { className: "sc-del", textContent: c.text });
      del.title = tx("editor.word_editor.pending_deletion", { author: c.author });
      out.push(del);
    }
  };
  const buttons = (at) => {
    for (const [id, end] of last) {
      if (end !== at) continue;
      const author = changes.find((c) => c.id === id)?.author || "AI";
      const box = document.createElement("span");
      box.className = "sc-change-buttons";
      box.append(
        authorTag(author),
        smallButton("icon:checkmark", "sc-ok", tx("editor.word_editor.accept_the_change_by", { author }), () => editor.commands.acceptChange(id)),
        smallButton("icon:dismiss", "sc-no", tx("editor.word_editor.reject_the_change_by", { author }), () => editor.commands.rejectChange(id)),
      );
      out.push(box);
    }
  };
  for (let i = 0; i < points.length - 1; i++) {
    const [a, b] = [points[i], points[i + 1]];
    extras(a);
    buttons(a);
    const text = source.slice(a, b);
    const ins = changes.find((c) => c.kind === "insertion" && c.from <= a && c.to >= b && b > a);
    if (ins) {
      const span = Object.assign(document.createElement("span"), { className: "sc-ins", textContent: text });
      span.title = tx("editor.word_editor.pending_acceptance", { author: ins.author });
      out.push(span);
    } else if (text) out.push(document.createTextNode(text));
  }
  extras(source.length);
  buttons(source.length);
  return out;
}

export function createWordEditor(
  element,
  { content, placeholder, fields = {}, roleWords = {}, onChange, onStats, onAction, onAsk, onFieldAction, onPassages, onDecided, onLatexChanges, onCiteUses, onReferenceHistory, onOpenLink, palette, language, spellcheck = true, personalWords = [], font, alignment, figureStyle, shortcuts, CM, debounceMs = 250 },
) {
  const keys = { bindings: shortcuts || {} };
  injectStyles();
  setPalette(palette);
  if (font) element.style.setProperty("--sc-word-font", font);
  const setTemplateAlignment = (value) => {
    for (const [key, align] of Object.entries(value || {})) element.style.setProperty(`--sc-align-${key}`, align);
  };
  setTemplateAlignment(alignment);
  // The labels the template puts on a line of their own (step 7a-2d).
  const labelStyles = () => {
    for (const key of ["abstract", "keywords"]) element.classList.toggle(`sc-label-heading-${key}`, fields[key]?.labelStyle === "heading");
    // A run-in label as the template prints it (step 7d-1).
    const look = Object.values(fields)[0]?.labelFont || "bold italic";
    for (const font of ["bold", "italic", "plain"]) element.classList.toggle(`sc-label-font-${font}`, look === font);
    // A heading label centred, as Springer Nature prints it (step 7d-2).
    element.classList.toggle("sc-label-heading-center", Object.values(fields)[0]?.labelHeadingAlign === "center");
    // The title and the authors on the left, as MDPI prints them (step 7d-3).
    element.classList.toggle("sc-title-left", Object.values(fields)[0]?.titleAlign === "left");
  };
  labelStyles();
  setFigureStyle(element, figureStyle || {});
  setTableStyle(element, figureStyle || {});
  setStatementStyle(figureStyle || {});
  // The web engine's spellcheck is off: Sciribe's own underlines misspelt words (spell.js).
  const attributes = (lang) => ({
    class: "sc-word-page", spellcheck: "false", lang: lang || "en-US",
    "aria-label": tx("editor.word_editor.the_paper_s_text"),
  });
  let timer = null;
  let statsTimer = null;
  let foldWhenAttached = false; // the LaTeX view opened before its editor was attached
  let reviewBusy = ""; // why the Literature review buttons are greyed while one runs
  // The fields' AI actions (field_ai.js); made once the editor exists, used by the
  // fields' tags from then on.
  let fieldAI = null;
  const fieldTagAI = { tagState: (key) => fieldAI?.tagState(key) ?? null, run: (key) => fieldAI?.run(key) };
  const sendStats = () => {
    clearTimeout(statsTimer);
    statsTimer = setTimeout(() => onStats?.(documentStats(editor.state)), 120);
  };
  // Citations and the References section (PLAN.md §3, steps 1b and 2): made before the
  // editor, whose section and button ask them.
  const citations = createCitations();
  let refsInfo = { name: "References", heading: "" };
  // A citation's tip, in both views: each paper, or why it shows [?].
  const citeTip = (keys) =>
    keys
      .map((k) => (citations.item(k) ? describe(citations.item(k)) : tx("editor.word_editor.is_not_in_the_paper", { k })))
      .join("\n");
  const citeSources = (doc) => {
    const out = [];
    doc.descendants((node) => {
      if (node.type.name === "latexInline" && parseCite(node.attrs.source)) out.push(node.attrs.source);
      return node.type.name !== "latexInline";
    });
    return out;
  };
  const editor = new Editor({
    element,
    content: content && content.content && content.content.length ? content : undefined,
    extensions: [
      StarterKit.configure({
        heading: { levels: [1, 2, 3] },
        document: false, // FieldDocument: the opening fields, then the body
        blockquote: false, // Quotation below
        code: false,
        codeBlock: false,
        horizontalRule: false,
        strike: false,
        link: false,
        underline: false,
        bold: false,
        italic: false,
        hardBreak: false,
      }),
      FieldDocument,
      ...fieldNodes(fields, (action) => onFieldAction?.(action), fieldTagAI),
      FieldLabel,
      FieldKeys.configure({ fields }),
      keywordChips(fields),
      Bold.extend(noKeys),
      Italic.extend(noKeys),
      Underline.extend(noKeys),
      // A tracked deletion (<del data-change>) is not a strikethrough.
      Strike.extend({
        ...noKeys,
        parseHTML: () => [{ tag: "s" }, { tag: "strike" }, { tag: "del:not([data-change])" }],
      }),
      Subscript,
      Superscript,
      LinkMark,
      LineBreak,
      Quotation,
      editorShortcuts(keys),
      BlockIds,
      HeadingRole,
      Alignment,
      LatexBlock,
      EquationKeys,
      Figure,
      TableFigure,
      TableCaption,
      Statement,
      SciTable,
      SciRow,
      SciHeader,
      SciCell,
      LatexInline,
      Footnote,
      FootnoteList,
      PageBreak,
      ColumnBreak,
      NoBreakInHeadings,
      Insertion,
      Deletion,
      CommentMark,
      AnswerPassage,
      TrackedChanges,
      aiCitations({ references: () => references }),
      TrackEdits,
      PendingRanges,
      TextColor,
      Highlight,
      PageBreaks,
      fieldDecorations(fields, placeholder),
      // Literature review's button on a Related work heading (step 9a-1).
      reviewEntry({
        names: () => fieldAI?.names() || {},
        onOpen: (id) => onFieldAction?.({ kind: "review", id }),
        onReset: (id) => resetReviewSection(editor, id),
        busy: () => reviewBusy,
      }),
      ...referencesSection({
        info: () => refsInfo,
        citesAny: (doc) => citations.citesAny(citeSources(doc)),
        onEntry: (key) => onAction?.(`show_reference:${key}`),
      }),
    ],
    editorProps: { attributes: attributes(language) },
    onUpdate: ({ editor }) => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        // The AI history hears which changes were accepted or rejected, before the text.
        if (decided.size) onDecided?.(Object.fromEntries(decided));
        decided.clear();
        onChange?.(editor.getJSON(), changeCount(editor.state.doc));
      }, debounceMs);
      sendStats();
    },
    onSelectionUpdate: sendStats,
    onTransaction: sendStats, // also when a mark is switched on for the next typing
    onCreate: sendStats,
  });
  let notes = {}; // action -> what clicking does instead (step 8c-2c)
  let offline = {}; // action -> why it can't run now
  const decided = new Map(); // change id -> "accepted" / "rejected", until sent
  editor.on("transaction", ({ transaction }) => {
    const d = transaction.getMeta(DECIDED);
    if (d) for (const id of d.ids) decided.set(id, d.accept ? "accepted" : "rejected");
  });
  fieldAI = createFieldAI(editor, { fields, roleWords, language, onRun: (action) => onFieldAction?.(action) });
  const askBox = createAskBox(tiptapAskHost(editor), {
    onSend: (data) => onAsk?.(data),
    onRefused: (why) => onAsk?.({ refused: why }),
    blocked: () => offline.ask,
    onOpened: () => toolbar.hide(),
  });
  editor.sciribeAsk = askBox; // for the Ask shortcut
  editor.sciribeOpenLink = (href) => onOpenLink?.(href); // the link bar's Open (step 8)
  const toolbar = createSelectionToolbar(tiptapHost(editor), (action) => (action === "ask" ? askBox.open() : onAction?.(action)));
  // Comments (PLAN.md §2.4). Without the user's name, Python asks for it first, then
  // calls newComment again.
  // The user's name and what is shown, for both views' comments.
  const commentStore = { me: "", show: true, showResolved: false };
  const comments = createComments(
    editor,
    element,
    (states) => onPassages?.(states),
    (id, index) => onAction?.(`cite_insert:${id}:${index}`),
    (doi) => onAction?.(`open_doi:${doi}`),
    commentStore,
    (id, index) => onAction?.(`cite_remove:${id}:${index}`),
    (id, index, to) => onAction?.(`cite_replace:${id}:${index}:${to}`),
  );
  // The comments of the view shown (the LaTeX view's since step 8a-2b).
  const shownComments = () => (latexShown() && latexView?.sciribeComments) || comments;
  const startComment = (quiet = false) => {
    const why = shownComments().start();
    if (quiet) return why; // the Review menu: Python handles the answer
    if (why === "name") onAction?.("comment_name");
    else if (why) onAction?.(`comment_refused:${why}`);
    return why;
  };
  editor.sciribeComments = { startOrAsk: startComment };
  // Citation chips (step 1b): every \cite piece's text from citeproc, in the paper's
  // order, so the numbers follow the first citation as in the PDF.
  let citeFrame = 0;
  const refreshCitations = () => {
    citeFrame = 0;
    const found = [];
    editor.state.doc.descendants((node, pos) => {
      if (node.type.name !== "latexInline" || !parseCite(node.attrs.source)) return true;
      const deleted = node.marks.some((m) => m.type.name === "deletion");
      const inserted = node.marks.some((m) => m.type.name === "insertion");
      found.push({ source: node.attrs.source, deleted, inserted, pos });
      return false;
    });
    citations.setGone(new Map([...goneItems(referenceLogs(), references)].map(([k, op]) => [k, op.before])));
    const texts = citations.texts(found);
    found.forEach((c, i) => {
      const dom = editor.view.nodeDOM(c.pos);
      const chip = dom?.querySelector?.(".sc-cite");
      if (!chip) return;
      const { text, missing } = texts[i];
      if (chip.textContent !== text) chip.textContent = text;
      chip.classList.toggle("sc-cite-missing", missing.length > 0);
      chip.classList.toggle("sc-cite-sup", citations.superscript() && !missing.length);
      const parsed = parseCite(c.source);
      dom.title = tx("editor.word_editor.nclick_to_show_in_references", { value: citeTip(parsed.keys) });
    });
    // The References section's list: the cited papers in the style. Its heading is
    // remembered as typed, for adding it again after a removal.
    const section = findSection(editor.state.doc);
    if (section) refsInfo.heading = section.node.textContent.trim() || refsInfo.name;
    const list = section && editor.view.nodeDOM(section.pos)?.sciribeList;
    if (list) {
      const entries = citations.entries(found.map((c) => c.inserted));
      const html = entries
        .map((e) => `<div class="sc-ref-entry${e.state ? ` sc-ref-${e.state}` : ""}" data-key="${e.id.replace(/[&"<>]/g, "")}" title="${tx("editor.word_editor.open_in_references")}">${e.html}</div>`)
        .join("");
      if (list.sciribeHtml !== html) {
        list.innerHTML = html;
        list.sciribeHtml = html;
      }
    }
  };
  editor.sciribeCitations = {
    refreshSoon() {
      if (!citeFrame) citeFrame = requestAnimationFrame(refreshCitations);
    },
  };
  editor.on("update", () => editor.sciribeCitations.refreshSoon());
  // Cross-reference chips (Phase 5 step 2a): each one's number from its target's place.
  const xrefStyle = { name: "Figure", sectionName: "Section", sectionNumbers: "arabic", ...(figureStyle || {}) };
  editor.sciribeXrefStyle = xrefStyle; // the blocks described for the AI (ai_blocks.js)
  // A chart's figure edited again in the chart dialog (step 6b-1).
  editor.sciribeEditChart = async (pos) => {
    const node = editor.state.doc.nodeAt(pos);
    const chart = node?.type.name === "figure" ? await chartOf(node.attrs.asset) : null;
    if (!chart || document.querySelector(".sc-chart-dialog")) return;
    const id = node.attrs.id;
    openChartDialog({
      chart,
      onInsert: (asset, wide) => replaceChart(editor, id, asset, wide),
      onClose: () => editor.commands.focus(),
    });
  };
  let xrefFrame = 0;
  const refreshXrefs = () => {
    xrefFrame = 0;
    const targets = wordTargets(editor.state.doc, xrefStyle);
    const numbers = new Map(targets.filter((t) => t.key).map((t) => [t.key, t.number]));
    const what = new Map(targets.filter((t) => t.key).map((t) => [t.key, t]));
    editor.state.doc.descendants((node, pos) => {
      if (node.type.name !== "latexInline") return true;
      const label = xrefLabel(node.attrs.source, numbers);
      if (!label) return false;
      const dom = editor.view.nodeDOM(pos);
      const chip = dom?.querySelector?.(".sc-xref");
      if (!chip) return false;
      if (chip.textContent !== label.text) chip.textContent = label.text;
      chip.classList.toggle("sc-xref-missing", label.missing);
      const t = what.get(label.key);
      dom.title = label.missing
        ? tx("editor.word_editor.key_not_in_paper", { key: label.key })
        : tx("editor.word_editor.click_to_go_there_double", { value: t.text || label.key });
      return false;
    });
  };
  editor.sciribeXrefs = {
    refreshSoon() {
      // A timer, not an animation frame: drawn also while the window is hidden.
      if (!xrefFrame) xrefFrame = setTimeout(refreshXrefs, 0);
    },
    goTo(key) {
      const t = wordTargets(editor.state.doc, xrefStyle).find((x) => x.key === key);
      if (!t) return;
      // An equation is selected whole (its box opens); others get the cursor.
      if (t.kind === "equation" || t.kind === "algorithm") editor.chain().focus().setNodeSelection(t.pos).scrollIntoView().run();
      else if (t.kind === "statement" || t.kind === "table") editor.chain().focus().setTextSelection(t.pos + 2).scrollIntoView().run();
      else editor.chain().focus().setTextSelection(t.pos + 1).scrollIntoView().run();
    },
  };
  editor.on("update", () => editor.sciribeXrefs.refreshSoon());
  // The Assets tab (Phase 5 step 5a): drawn from this document; the panel asks for it
  // when the tab is shown.
  const assets = assetsTab(editor, xrefStyle, () => (latexShown() ? latexView : null));
  window.sciribeAssetsRefresh = () => assets.refresh();
  let xrefTarget = null; // the LaTeX view, when the picker is for it
  let xrefAt = 0;
  let tableTarget = null; // the LaTeX view, when the picker is for it
  const tablePicker = createTablePicker({
    onPick: (rows, cols) =>
      tableTarget ? tableTarget.sciribeImages?.insertTable(emptyTableLatex(rows, cols)) : insertTable(editor, rows, cols, xrefStyle.tableLines || "booktabs"),
    onClose: () => (tableTarget ? tableTarget.focus() : editor.commands.focus()),
  });
  const xrefPicker = createXrefPicker({
    targets: () => (xrefTarget ? latexTargets(xrefTarget.state.doc.toString(), xrefStyle) : wordTargets(editor.state.doc, xrefStyle)),
    style: xrefStyle,
    onPick: (t) => (xrefTarget ? insertLatexXref(xrefTarget, t, xrefStyle, xrefAt) : insertWordXref(editor, t, xrefStyle, xrefAt)),
    onClose: () => (xrefTarget ? xrefTarget.focus() : editor.commands.focus()),
  });
  // Where each reference is cited (step 3a), for the References tab: from the view
  // that is shown, sent when it changes.
  // The references removed in either view (ref_log.js).
  const referenceLogs = () => [
    ...(editor.state.doc.attrs.referenceLog || []),
    ...((latexView?.sciribeRefLog && latexView.state.field(latexView.sciribeRefLog.field, false)) || []),
  ];
  let usesTimer = null;
  let usesSent = "";
  const sendUses = () => {
    clearTimeout(usesTimer);
    usesTimer = setTimeout(() => {
      const shownLatex = latexShown();
      const uses = shownLatex ? usesInLatex(latexView.state.doc.toString(), fields) : usesInDoc(editor.state.doc, fields);
      // A citation of a removed reference back (a deletion rejected, Undo, also in the
      // other view, whose Undo takes back the switch): the reference comes back with it.
      const back = [...goneItems(referenceLogs(), references)].filter(([key, op]) => uses[key]?.count && !(op.after && uses[op.after.id]?.count)).map(([, op]) => op);
      if (back.length) onReferenceHistory?.({ undo: back, redo: [] });
      const json = JSON.stringify(uses);
      if (json === usesSent) return;
      usesSent = json;
      onCiteUses?.(uses);
    }, 200);
  };
  editor.on("update", sendUses);
  sendUses(); // the paper it opens with
  // Undo and Redo of a removal (ref_log.js): Python puts the reference back or takes it
  // away again. Not for the removal itself (Python made it) or a paper loaded.
  const reportLog = (before, after) => {
    if (before === after) return;
    const change = logDiff(before, after);
    if (change.undo.length || change.redo.length) onReferenceHistory?.(change);
  };
  editor.on("transaction", ({ transaction: tr }) => {
    if (tr.getMeta(OWN_LOG)) return;
    // The state after it, with what plugins appended (a rejected AI citation's reference).
    reportLog(tr.before.attrs.referenceLog || [], editor.state.doc.attrs.referenceLog || []);
  });
  // Insert citation (step 1d): one search box for both views, at the cursor.
  let citeTarget = null; // the LaTeX editor it was opened from, or null: the Word view
  const picker = createCitePicker({
    references: () => references,
    onPick: (key) => {
      if (!citeTarget) return insertCitation(editor, key);
      const view = citeTarget;
      const change = latexCitation(view.state.doc.toString(), view.state.selection.main.head, key);
      if (!change) return view.focus();
      const end = change.from + change.insert.length;
      view.dispatch({ changes: change, selection: { anchor: end }, userEvent: "input.complete", scrollIntoView: true });
      view.focus();
    },
    onAdd: () => onAction?.("add_reference"),
    onClose: () => (citeTarget ? citeTarget.focus() : editor.commands.focus()),
  });
  editor.sciribePickCitation = () => {
    citeTarget = null;
    const at = editor.state.selection.to;
    const rect = editor.view.coordsAtPos(at);
    picker.open(rect);
  };
  setPersonalWords(personalWords);
  let spelling = { language, enabled: spellcheck }; // the paper's, for the LaTeX view too
  const spellAdd = (w) => onAction?.(`spell_add:${w}`);
  const spell = attachWordSpell(editor, { ...spelling, onAdd: spellAdd });
  // Typed quotes follow the paper's language; first, so labels and the like see them.
  editor.registerPlugin(quotesPlugin(() => spelling.language), (p, all) => [p, ...all]);
  const word = wordTarget(editor);
  word.spell = spell;
  word.ask = { open: () => askBox.open(), blocked: () => offline.ask, keys: () => keys.bindings["ai.ask"] };
  word.comment = { start: startComment, blocked: () => comments.target().reason, keys: () => keys.bindings["review.new_comment"] };
  word.showInPdf = { keys: () => keys.bindings["view.show_in_pdf"] };
  word.plainKeys = () => keys.bindings["edit.paste_plain"];
  word.change = {
    at: () => changeAtCursor(editor),
    decide: (id, accept) => (accept ? editor.commands.acceptChange(id) : editor.commands.rejectChange(id)),
  };
  editor.sciribePastePlain = () => pastePlain(word, (action) => onAction?.(action));
  const contextMenu = createContextMenu(word, (action) => onAction?.(action));
  // A block's id, or a piece's {id, source, index}.
  // ⌘Z / ⌘⇧Z with the focus outside any text (a button in the side panel, a dialog
  // left open): Undo and Redo in the paper's view that is shown, the focus staying
  // where it is, as in desktop editors. In text boxes and the editors, their own.
  const onUndoKeys = (event) => {
    const mod = MAC ? event.metaKey : event.ctrlKey;
    if (!mod || event.altKey || event.defaultPrevented) return;
    const key = event.key.toLowerCase();
    const redo = (key === "z" && event.shiftKey) || (!MAC && key === "y" && !event.shiftKey);
    if (!(key === "z" || redo)) return;
    const t = event.target;
    if (t?.closest?.("input, textarea, select, [contenteditable='true'], .cm-editor")) return;
    event.preventDefault();
    if (latexShown()) (redo ? CM.redo : CM.undo)(latexView);
    else editor.commands[redo ? "redo" : "undo"]();
  };
  document.addEventListener("keydown", onUndoKeys);
  element.addEventListener("sciribe-show-references", (event) => {
    if (event.detail?.length) onAction?.(`show_reference:${event.detail.join(",")}`);
  });
  element.addEventListener("sciribe-open-latex", (event) => {
    const d = event.detail;
    if (typeof d === "string") onAction?.(`open_latex:${d}`);
    else if (d?.id) onAction?.(`open_latex:${d.id}:${d.index}:${d.source}`);
  });
  let latexMenu = null;
  let latex = null;
  let latexView = null;
  let latexTracking = [false, ""]; // Track changes, for a LaTeX editor attached later
  let outline = null; // the outline pane (step 11), once attached
  let references = []; // the paper's references, for completing \cite keys: { id, authors, year, title }
  let latexKeysOff = null;
  const latexShown = () => !!latex && latex.dom.offsetParent !== null && !!CM;
  const latexAI = () => latexView?.sciribeAI || null;

  return {
    editor,
    // fresh: another paper, whose removed references start empty (ref_log.js).
    setContent(json, fresh = false) {
      if (fresh && latexView?.sciribeRefLog) {
        latexView.dispatch({ effects: latexView.sciribeRefLog.clear.of(null), annotations: CM.Transaction.addToHistory.of(false) });
      }
      editor
        .chain()
        .setMeta(NO_TRACK, true)
        .setMeta(OWN_LOG, true)
        .setContent(json, { emitUpdate: false })
        .command(({ tr }) => !!tr.setDocAttribute("comments", json?.attrs?.comments || []))
        .command(({ tr }) => !!tr.setDocAttribute("referenceLog", fresh ? [] : editor.state.doc.attrs.referenceLog || []))
        .run();
      sendStats();
      sendUses();
      latexView?.sciribeFields?.refresh(); // the authors' buttons follow the document
    },
    // Undo and Redo act on the view that is shown (CM: NiceGUI's CodeMirror module).
    undo() {
      if (latexShown()) return CM.undo(latexView) && latexView.focus();
      return editor.chain().focus().undo().run();
    },
    redo() {
      if (latexShown()) return CM.redo(latexView) && latexView.focus();
      return editor.chain().focus().redo().run();
    },
    // Track changes (PLAN.md §2.4): the user's edits recorded with their name.
    setTracking(on, author) {
      setTracking(editor, on, author);
      latexTracking = [on, author];
      latexView?.sciribeChanges?.setTracking(on, author);
    },
    // Apply AI edits directly: AI results accepted at once (while tracking is off).
    setAiDirect(direct) {
      editor.storage.trackedChanges.aiDirect = !!direct;
    },
    goToChange: (direction) =>
      latexShown() ? !!latexView.sciribeChanges?.goTo(direction) : goToChange(editor, direction),
    // The LaTeX view's pending changes: set with its text, read back for the sync.
    setLatexChanges(payload) {
      latexView?.sciribeChanges?.set(payload);
      latexView?.sciribeComments?.set(payload);
    },
    latexChanges() {
      const changes = latexView?.sciribeChanges?.get();
      return changes ? { ...changes, ...(latexView.sciribeComments?.get() || {}) } : null;
    },
    // The AI history (PLAN.md §2.4): an action's changes selected, or rejected.
    showChanges(ids) {
      if (latexShown()) return !!latexView.sciribeChanges?.show(ids);
      const spans = changeSpans(editor.state.doc).filter((s) => ids.includes(s.changeId));
      if (!spans.length) return false;
      const from = Math.min(...spans.map((s) => s.from));
      const to = Math.max(...spans.map((s) => s.to));
      editor.chain().focus().setTextSelection({ from, to }).scrollIntoView().run();
      return true;
    },
    // A block the preview left out (Phase 9 step 9c): selected and in view, by its id.
    showBlock(id) {
      let found = null;
      editor.state.doc.descendants((node, pos) => {
        if (found !== null) return false;
        if (node.attrs?.id === id) found = { node, pos };
        return found === null;
      });
      if (!found) return false;
      const chain = editor.chain().focus();
      if (found.node.isAtom || found.node.isLeaf) chain.setNodeSelection(found.pos);
      else chain.setTextSelection({ from: found.pos + 1, to: found.pos + found.node.nodeSize - 1 });
      chain.scrollIntoView().run();
      return true;
    },
    // The first place a text stands in one run of text, selected and in view (the tour
    // selects a sentence to show the AI toolbar).
    selectText(text) {
      let found = null;
      editor.state.doc.descendants((node, pos) => {
        if (found !== null) return false;
        const at = node.isText ? node.text.indexOf(text) : -1;
        if (at >= 0) found = pos + at;
        return found === null;
      });
      if (found === null) return false;
      editor.chain().focus().setTextSelection({ from: found, to: found + text.length }).scrollIntoView().run();
      return true;
    },
    rejectChanges: (ids) =>
      latexShown() ? !!latexView.sciribeChanges?.decide(ids, false) : editor.commands.rejectChanges(ids),
    showComment: (id) => comments.showComment(id),
    selectPassage: (id) => comments.selectPassage(id),
    // New comment (Review menu): "" when a card opened, "name" when the user's name is
    // needed first, else why it can't be done.
    newComment: () => startComment(true),
    setYourName(name) {
      commentStore.me = name || "";
      comments.redraw();
      latexView?.sciribeComments?.redraw();
    },
    setCommentsShown(show, resolved) {
      commentStore.show = !!show;
      commentStore.showResolved = !!resolved;
      comments.refresh();
      latexView?.sciribeComments?.refresh();
    },
    // The selection toolbar hidden (`busy`); the field tags greyed, saying `why`.
    setAiBusy(busy, why) {
      toolbar.setBusy(busy);
      fieldAI.setBusy(why);
      latexView?.sciribeToolbar?.setBusy(busy);
    },
    setAiOffline(reasons) {
      offline = reasons || {};
      toolbar.setOffline(reasons);
      latexView?.sciribeToolbar?.setOffline(reasons);
      fieldAI.setOffline(reasons);
    },
    setAiNotes(given) {
      notes = given || {};
      toolbar.setNotes(notes);
      latexView?.sciribeToolbar?.setNotes(notes);
    },
    openAsk: () => (latexShown() ? latexView.sciribeAsk?.open() : askBox.open()),
    // The outline pane (step 11): drawn into the element with this DOM id.
    attachOutline(domId) {
      const box = document.getElementById(domId);
      if (!box || outline) return;
      outline = createOutline(box, {
        editor,
        sections: () => fieldAI.sections(),
        fields,
        latexView: () => latexView,
        latexShown,
        scroller: () => element.closest(".overflow-auto"),
      });
    },
    // The paper's references (PLAN.md §3), for completing \cite keys in the LaTeX view.
    // With them, the citation style and the full references (CSL-JSON) for the chips.
    setReferences(list, cite = null) {
      references = Array.isArray(list) ? list : [];
      if (cite) {
        citations.set(cite);
        refsInfo = {
          name: cite.name || "References",
          heading: cite.heading || cite.name || "References",
          refname: cite.refname || "refname",
          bst: cite.bst || "plain",
        };
        latexView?.sciribeFields?.refresh(); // the LaTeX view's + References
        latexView?.sciribeStyleNote?.();
        // The button's state and the section's rule follow the references.
        editor.view.dispatch(editor.state.tr.setMeta(REFRESH, true).setMeta("addToHistory", false));
        editor.sciribeCitations.refreshSoon();
      }
    },
    // The outline pane was shown again: drawn if the paper changed meanwhile.
    outlineShown: () => outline?.shown(),
    // Literature review (step 9a-1): what its dialog shows; `heading` and `selection`
    // from the LaTeX view (its cursor's section and selected text), else this view's.
    reviewData(id = "", heading = "", selection = null) {
      return reviewData(editor, fieldAI.sections(), fieldAI.names(), { id, heading, selection });
    },
    // The LaTeX view's cursor for Literature review: the heading of the section it is
    // in (as the Word view writes it) and the text selected, or null without the view.
    latexReviewPlace() {
      if (!latexShown()) return null;
      const state = latexView.state;
      const { from, to, head } = state.selection.main;
      const before = state.doc.sliceString(0, head);
      const all = [...before.matchAll(/\\(?:sub){0,2}section\*?\s*\{((?:[^{}]|\{[^{}]*\})*)\}/g)];
      const title = all.at(-1)?.[1] || "";
      return { heading: title.replace(/\\([&%$#_{}])/g, "$1").trim(), selection: from < to ? state.doc.sliceString(from, to) : "" };
    },
    // A Related work section added after the introduction, named `name`: its id.
    addReviewSection: (name) => addReviewSection(editor, fieldAI.sections(), name),
    setReviewSection: (id) => setReviewSection(editor, id),
    resetReviewSection: (id) => resetReviewSection(editor, id),
    // The review's text (step 9d), written in this view's document in both views (the
    // LaTeX view is written again from it): its place marked, then filled or applied.
    beginReviewText: (id, mode, selected) => beginReviewText(editor, fieldAI.sections(), fieldAI.names(), id, mode, selected),
    reviewInsert: (id, paragraphs, changeId, author, mode, comment = null) => insertPending(editor, id, paragraphs, changeId, author, mode, comment),
    reviewCancel: (id) => cancelPending(editor, id),
    // While a review runs, its heading buttons are greyed with `why` ("" when done).
    setReviewBusy(why) {
      reviewBusy = why || "";
      editor.view.dispatch(editor.state.tr.setMeta("addToHistory", false));
    },
    changesPending: (ids) => changesPending(editor.state.doc, ids),
    // A comment the AI just added opened beside its text, as the other AI actions'
    // are (the review's flagged citations; in the LaTeX view once it is written again).
    openComment(id) {
      commentStore.show = true;
      if (latexShown()) latexView.sciribeComments?.open(id);
      else comments.showComment(id);
    },
    // From the AI menu: the field is put back first if the paper has none (the field
    // tag's ✦ is in the field, so it is there).
    fieldSuggestData(key) {
      if (!ensureField(editor.view, key, fields)) return { refused: tx("editor.word_editor.this_template_has_no_field", { key }) };
      return fieldAI.data(key);
    },
    // The most keywords (the paper's, the template's, or 7) and the note shown when
    // typing goes past it.
    setKeywordLimit(most, note) {
      if (!fields.keywords) return;
      fields.keywords.maxItems = most || null;
      fields.keywords.limitNote = note || "";
      editor.state.doc.forEach((node, pos) => {
        if (node.type.name === "keywords") editor.view.nodeDOM(pos)?.sciribeCount?.(node);
      });
    },
    // The most words the abstract may have (the paper's, the template's, or 250).
    setAbstractWords(most) {
      if (!fields.abstract) return;
      fields.abstract.maxWords = most || null;
      editor.state.doc.forEach((node, pos) => {
        if (node.type.name === "abstract") editor.view.nodeDOM(pos)?.sciribeCount?.(node);
      });
    },
    applyFieldSuggestion: (key, text, changeId, author) => fieldAI.apply(key, text, changeId, author),
    // Ask's answer goes to the AI tab and the text stays as it is: the mark comes
    // off, and the selection is kept for *Add as comment*.
    answerShown(id) {
      if (latexAI()?.has(id)) return latexAI().cancelPending(id); // no comments there
      const range = pendingRange(editor, id);
      if (range && !range.point) comments.remember(id, range);
      cancelPending(editor, id);
    },
    // Explain: the selection now is the passage its answer is about.
    rememberPassage: (id, range) => shownComments().remember(id, range),
    forgetPassage: (id) => {
      comments.forget(id);
      latexView?.sciribeComments?.forget(id);
    },
    dropLatexComments: (ids) => latexView?.sciribeComments?.drop(ids),
    hasPassage: (id) => comments.hasPassage(id),
    addAIComment: (id, text, question) => comments.addAI(id, text, question),
    // Find citations (step 8a): its comments, and Insert's citation once the
    // reference is in the paper.
    addCitationComments: (passage, groups) => shownComments().addCitations(passage, groups),
    citeAt: (id, index, key, ops) => shownComments().citeAt(id, index, key, ops),
    uncite: (id, index, ops) => shownComments().uncite(id, index, ops),
    recite: (id, index, to, key, ops, drop) => shownComments().recite(id, index, to, key, ops, drop),
    citationLine: (id, index) => shownComments().citationLine(id, index),
    latexWith: (id, text, insert) => (latexAI()?.has(id) ? latexAI().textWith(id, text, insert) : null),
    insertPending: (id, paragraphs, changeId, author, mode) =>
      latexAI()?.has(id)
        ? latexAI().insertPending(id, paragraphs, changeId, author)
        : insertPending(editor, id, paragraphs, changeId, author, mode),
    // kind: "bullet" or "ordered". Turns the paragraphs into that list, changes
    // the list's kind, or turns the list back into paragraphs.
    toggleList: (kind) => editor.chain().focus()[kind === "ordered" ? "toggleOrderedList" : "toggleBulletList"]().run(),
    toggleQuotation: () => toggleQuotation(editor),
    getJSON: () => editor.getJSON(),
    // Before switching views: the text not yet sent (typing is sent after a short
    // pause) given now, with the decisions made since; the pause's send cancelled.
    flushChanges() {
      clearTimeout(timer);
      const out = { decided: Object.fromEntries(decided), doc: editor.getJSON() };
      decided.clear();
      return out;
    },
    // The author form's result; useForm drops the authors written by hand in LaTeX.
    setAuthors(data, useForm) {
      const done = setAuthors(editor, data, useForm);
      latexView?.sciribeFields?.refresh();
      return done;
    },
    // In the LaTeX view, the same on its selection (latex_ai.js, step 10b); a result
    // goes back to the view its action started in.
    // Whether the LaTeX view is on screen (after a switch, before acting there).
    latexIsShown: () => !!latexShown() && !!latexView,
    beginPending: (id, block = false) => (latexShown() ? latexAI().beginPending(id, block) : beginPending(editor, id)),
    readSelection: () => (latexShown() ? latexAI().readSelection() : readSelection(editor)),
    readCursorParagraph: () => (latexShown() ? latexAI().readCursorParagraph() : readCursorParagraph(editor)),
    // Where the cursor is, for Show in PDF (step 9e): the LaTeX view's line, or the
    // ids of the Word view's blocks around it, the innermost first.
    cursorPlace() {
      if (latexShown()) return { line: latexView.state.doc.lineAt(latexView.state.selection.main.head).number };
      const { $from } = editor.state.selection;
      const ids = [];
      for (let d = $from.depth; d >= 1; d--) if ($from.node(d).attrs?.id) ids.push($from.node(d).attrs.id);
      const after = editor.state.selection.node?.attrs?.id; // a selected figure, table, ...
      if (after) ids.unshift(after);
      return { ids };
    },
    cancelPending: (id) => (latexAI()?.has(id) ? latexAI().cancelPending(id) : cancelPending(editor, id)),
    // Ask handing its request to Find citations or Refine & cite (step 8c-2c
    // increment 5): the marked text selected again (the cursor, without one).
    selectPending(id) {
      if (latexAI()?.has(id)) return latexAI().selectPending(id);
      const range = pendingRange(editor, id);
      if (!range) return false;
      cancelPending(editor, id);
      editor.chain().focus().setTextSelection(range.point ? range.from : { from: range.from, to: range.to }).run();
      return true;
    },
    applyPending(id, segments, changeId, author, comment = null) {
      const done = latexAI()?.has(id)
        ? latexAI().applyPending(id, segments, changeId, author, comment)
        : applyPending(editor, id, segments, changeId, author, comment);
      // Its comment (Refine & cite's papers) open beside it.
      if (done && comment) {
        commentStore.show = true;
        if (latexShown()) latexView.sciribeComments?.open(comment.id);
        else comments.showComment(comment.id); // the cursor at its start, so it stays open
      }
      return done;
    },
    // Review → Accept change / Reject change (P2): the change the cursor is in, in the
    // view that is shown; false when the cursor is in none.
    decideAtCursor(accept) {
      if (latexShown()) {
        return latexDecideAndGoOn(latexView, accept);
      }
      return decideAndGoOn(editor, accept);
    },
    resolveAll: (accept, author) =>
      latexShown() ? !!latexView.sciribeChanges?.decide(null, accept) : editor.commands.resolveAll(accept, author ?? null),
    // Normal text and headings; the fields keep their own style (false).
    setBlockType(type, level) {
      if (inField(editor.state)) return false;
      const chain = editor.chain().focus();
      return (type === "heading" ? chain.setHeading({ level }) : chain.setParagraph()).run();
    },
    // The References tab's "Cited 3 times" (step 3a): the next citation of `key` after
    // the cursor, going round, in the view that is shown.
    // The citations and reference list as the Word view draws them, for the PDF in a
    // style other than the template's (step 6a-2).
    printCitations(sources) {
      return citations.forPrint(Array.isArray(sources) ? sources : []);
    },
    goToCitation(key) {
      if (latexShown()) {
        const view = latexView;
        const found = nextAfter(latexCitesOf(view.state.doc.toString(), key), view.state.selection.main.head);
        if (!found) return;
        view.dispatch({ selection: { anchor: found.from, head: found.to }, effects: CM.EditorView.scrollIntoView(found.from, { y: "center" }) });
        view.focus();
        return;
      }
      const chips = chipsCiting(editor.state.doc, key).map((c) => ({ from: c.pos }));
      const found = nextAfter(chips, editor.state.selection.from);
      if (!found) return;
      editor.chain().focus().setNodeSelection(found.from).run();
      const dom = editor.view.nodeDOM(found.from);
      dom?.scrollIntoView?.({ block: "center", behavior: "smooth" });
    },
    // Remove reference and its citations (step 3a): `key` taken out of each citation,
    // a citation of it alone deleted. An ordinary edit: tracked with Track changes on.
    // One step in the view's Undo with the reference (`item`, at `index`), which Undo
    // brings back (ref_log.js).
    removeReference(key, item, index) {
      const entry = logEntry([{ before: item, after: null, index }]);
      if (latexShown()) {
        const view = latexView;
        const changes = latexRemoval(view.state.doc.toString(), key);
        view.dispatch({
          changes,
          effects: view.sciribeRefLog.add.of(entry),
          userEvent: "delete.cite",
          annotations: CM.isolateHistory ? [CM.isolateHistory.of("full")] : [],
        });
        return changes.length;
      }
      const chips = chipsCiting(editor.state.doc, key);
      const { tr, schema } = editor.state;
      closeHistory(tr);
      tr.setMeta(OWN_LOG, true).setDocAttribute("referenceLog", [...(tr.doc.attrs.referenceLog || []), entry]);
      for (const { pos, node } of chips.reverse()) {
        const rest = withoutKey(node.attrs.source, key);
        if (rest) {
          const marks = node.marks.filter((m) => m.type.name !== "insertion");
          tr.replaceWith(pos, pos + node.nodeSize, schema.nodes.latexInline.create({ ...node.attrs, source: rest }, null, marks));
          continue;
        }
        // The space before a citation goes with it ("roots [1]." → "roots."), a
        // non-breaking one (LaTeX's ~) too.
        const before = tr.doc.resolve(pos).nodeBefore;
        const space = before?.isText && /[ \u00a0]$/.test(before.text) ? 1 : 0;
        tr.delete(pos - space, pos + node.nodeSize);
      }
      editor.view.dispatch(tr);
      return chips.length;
    },
    // Changes to the references from the References tab (Edit, step 3b; Tidy up, step
    // 5b): ops as ref_log.js keeps them, and keys renamed in every citation, renames:
    // { old: new }, pending deletions too (not a tracked change: the same paper is
    // cited). One step in the view's Undo. The number of citations changed.
    changeReferences(ops, renames = {}) {
      const entry = logEntry(ops);
      const renaming = Object.keys(renames).length > 0;
      if (latexShown()) {
        const view = latexView;
        const changes = renaming ? latexRenaming(view.state.doc.toString(), renames) : [];
        view.dispatch({
          changes,
          effects: view.sciribeRefLog.add.of(entry),
          userEvent: "edit.cite", // not a tracked change
          annotations: CM.isolateHistory ? [CM.isolateHistory.of("full")] : [],
        });
        return changes.length;
      }
      const { tr, schema } = editor.state;
      closeHistory(tr);
      tr.setMeta(OWN_LOG, true).setMeta(NO_TRACK, true).setDocAttribute("referenceLog", [...(tr.doc.attrs.referenceLog || []), entry]);
      let count = 0;
      if (renaming) {
        tr.doc.descendants((node, pos) => {
          if (node.type.name !== "latexInline") return true;
          const source = withKeysRenamed(node.attrs.source, renames);
          if (source !== node.attrs.source) {
            tr.replaceWith(pos, pos + node.nodeSize, schema.nodes.latexInline.create({ ...node.attrs, source }, null, node.marks));
            count += 1;
          }
          return false;
        });
      }
      editor.view.dispatch(tr);
      return count;
    },
    editReference(before, after, index) {
      return this.changeReferences([{ before, after, index }], before.id === after.id ? {} : { [before.id]: after.id });
    },
    // References added or updated in the References tab (step 3b-2): already in the
    // paper; logged as one step in the view's Undo, which takes them away again.
    logReferences(ops) {
      if (!ops?.length) return;
      const entry = logEntry(ops);
      if (latexShown()) {
        const view = latexView;
        view.dispatch({
          effects: view.sciribeRefLog.add.of(entry),
          userEvent: "edit.cite",
          annotations: CM.isolateHistory ? [CM.isolateHistory.of("full")] : [],
        });
        return;
      }
      const { tr } = editor.state;
      closeHistory(tr);
      tr.setMeta(OWN_LOG, true).setMeta(NO_TRACK, true).setDocAttribute("referenceLog", [...(tr.doc.attrs.referenceLog || []), entry]);
      editor.view.dispatch(tr);
    },
    // A notice from Python with one action, which comes back as `action`.
    toast: (text, label, action) => showToast(text, label, () => onAction?.(action)),
    // Insert → Citation and the toolbar's button, in the view that is shown.
    pickCitation() {
      if (latexShown()) latexView.sciribePickCitation?.();
      else editor.sciribePickCitation();
    },
    // Insert → Equation and the toolbar's button (Phase 5 step 4a-1): a numbered
    // equation at the cursor, its box open; in the LaTeX view an equation environment
    // after the cursor's paragraph, the cursor in it.
    // Insert → Theorem/proof (step 4b-1): a theorem, its kind chosen in its bar.
    insertStatement() {
      if (latexShown()) latexView.sciribeImages?.insertStatement();
      else insertStatement(editor);
    },
    insertAlgorithm() {
      if (latexShown()) latexView.sciribeImages?.insertAlgorithm();
      else insertAlgorithm(editor);
    },
    // Insert → Footnote, the toolbar's button (step 7a): in the view shown.
    insertFootnote() {
      if (latexShown()) {
        LATEX_COMMANDS["insert.footnote"](latexView);
        latexView.focus();
      } else insertFootnote(editor);
    },
    // Insert → Link and ⌘K (step 8): the link box, or \\href{}{…} in the LaTeX view.
    insertLink() {
      if (latexShown()) {
        insertLatexLink(latexView);
        latexView.focus();
      } else openLinkBox(editor);
    },
    insertEquation() {
      if (latexShown()) latexView.sciribeImages?.insertEquation();
      else insertEquation(editor);
    },
    // Insert → Table and the toolbar's button (Phase 5 step 3): the size picked in a
    // grid, the table drawn with the template's lines; in the LaTeX view its LaTeX
    // written after the cursor's paragraph (3b).
    pickTable() {
      if (latexShown()) {
        tableTarget = latexView;
        const at = latexView.state.selection.main.head;
        tablePicker.open(latexView.coordsAtPos(at) || latexView.dom.getBoundingClientRect());
      } else {
        tableTarget = null;
        tablePicker.open(editor.view.coordsAtPos(editor.state.selection.from));
      }
    },
    // Insert → Cross-reference and the toolbar's button (Phase 5 step 2a).
    pickCrossRef() {
      if (latexShown()) {
        xrefTarget = latexView;
        xrefAt = latexView.state.selection.main.head;
        xrefPicker.open(latexView.coordsAtPos(xrefAt) || latexView.dom.getBoundingClientRect());
      } else {
        xrefTarget = null;
        xrefAt = editor.state.selection.to;
        xrefPicker.open(editor.view.coordsAtPos(xrefAt));
      }
    },
    // bold, italic, underline, strike, subscript or superscript
    toggleMark: (name) => editor.chain().focus().toggleMark(name).run(),
    setShortcuts(bindings) {
      keys.bindings = bindings || {};
    },
    setColour: (kind, name) => applyColour(editor, kind, name),
    setLanguage(lang, check) {
      fieldAI.setLanguage(lang);
      editor.setOptions({ editorProps: { ...editor.options.editorProps, attributes: attributes(lang) } });
      spelling = { language: lang, enabled: check };
      spell.setLanguage(lang, check);
      latexView?.sciribeSpell?.setLanguage(lang, check);
    },
    setFont: (value) => element.style.setProperty("--sc-word-font", value),
    setAlign: (value) => setAlign(editor, value),
    insertPageBreak: () => editor.chain().focus().insertPageBreak().run(),
    insertColumnBreak: () => editor.chain().focus().insertColumnBreak().run(),
    // Insert → Image: files Python kept in the paper ("<id>/<name>"), at the cursor, in
    // the view that is shown.
    insertImages: (assets) => (latexShown() ? latexView.sciribeImages?.insert(assets) : insertFigures(editor, assets)),
    // Insert → Chart from data (Phase 5 step 6a-1): the chart dialog; the chart goes in
    // as a figure in the view shown, its caption typed next.
    // Charts drawn again in the paper's style (step 6b-2): {old ref: new ref}. The
    // figures in both views point to the new files; not an Undo step, not tracked.
    replaceAssets(refs) {
      const swap = (text) => Object.entries(refs).reduce((s, [old, next]) => s.split(`assets/${old}`).join(`assets/${next}`), text);
      const tr = editor.state.tr;
      editor.state.doc.descendants((node, pos) => {
        if (node.type.name === "figure" && refs[node.attrs.asset]) tr.setNodeMarkup(pos, null, { ...node.attrs, asset: refs[node.attrs.asset] });
        else if (node.type.name === "latexBlock" && node.attrs.source?.includes("assets/")) {
          const source = swap(node.attrs.source);
          if (source !== node.attrs.source) tr.setNodeMarkup(pos, null, { ...node.attrs, source });
        }
        return true;
      });
      if (tr.docChanged) editor.view.dispatch(tr.setMeta("addToHistory", false).setMeta(NO_TRACK, true));
      if (latexShown()) {
        const text = latexView.state.doc.toString();
        const changes = [];
        for (const [old, next] of Object.entries(refs)) {
          for (let i = text.indexOf(`assets/${old}`); i >= 0; i = text.indexOf(`assets/${old}`, i + 1)) changes.push({ from: i + 7, to: i + 7 + old.length, insert: next });
        }
        changes.sort((a, b) => a.from - b.from);
        if (changes.length) latexView.dispatch({ changes, annotations: CM.Transaction.addToHistory.of(false) });
      }
    },
    insertChart() {
      const view = latexShown() ? latexView : null;
      openChartDialog({
        onInsert: (asset, wide) => (view ? view.sciribeImages?.insert([asset], wide) : insertFigures(editor, [asset], null, wide ? { wide } : {})),
        onClose: () => (view ? view.focus() : editor.commands.focus()),
      });
    },
    // Part of the figure style changed (step 2b: the paper's figure name); references
    // written with the old name renamed, not as an undoable edit (it is a setting).
    setFigureStyle(style) {
      const old = xrefStyle.name;
      Object.assign(xrefStyle, style);
      setFigureStyle(element, xrefStyle);
      setTableStyle(element, xrefStyle);
      setStatementStyle(xrefStyle);
      restyleStatements(editor);
      if (style.name && style.name !== old) {
        const tr = editor.state.tr;
        if (rewriteRefs(tr, nameRewrite(old, style.name))) editor.view.dispatch(tr.setMeta("addToHistory", false).setMeta(NO_TRACK, true));
      }
      editor.sciribeXrefs.refreshSoon();
    },
    setTemplateAlignment,
    // The template's fields changed (step 7a-2d): on or off, labels, names; the
    // paper's content is sent after.
    setFields(next) {
      for (const key of Object.keys(fields)) delete fields[key];
      Object.assign(fields, next || {});
      labelStyles();
      editor.state.doc.forEach((node, pos) => {
        if (node.type.name === "authors") editor.view.nodeDOM(pos)?.sciribeDraw?.();
      });
    },
    setPageBreaks: (breaks, total) => setPageBreaks(editor, breaks, total),
    focus: () => editor.commands.focus(),
    // The same right-click menu for the LaTeX view's CodeMirror editor.
    attachLatexMenu: (view) => {
      latexMenu?.destroy();
      latexKeysOff?.();
      latexView = view;
      latex = latexTarget(view);
      // Spellcheck there too (Phase 8a-2), once per LaTeX editor; a word added in one view
      // counts in the other.
      if (CM && !view.sciribeSpell) view.sciribeSpell = attachLatexSpell(view, CM, { ...spelling, onAdd: spellAdd });
      view.sciribeSpell?.setLanguage(spelling.language, spelling.enabled);
      latex.spell = view.sciribeSpell;
      // Right-click → New comment there too (step 8a-2b).
      view.sciribeStartComment = startComment;
      latex.comment = { start: startComment, blocked: () => view.sciribeComments?.target().reason, keys: () => keys.bindings["review.new_comment"] };
      latex.showInPdf = { keys: () => keys.bindings["view.show_in_pdf"] };
      latex.plainKeys = () => keys.bindings["edit.paste_plain"];
      latex.change = {
        at: () => view.sciribeChanges?.atCursor() ?? null,
        decide: (id, accept) => view.sciribeChanges?.decide([id], accept),
      };
      // Ask in its right-click menu too (P2), once the AI toolbar is attached below.
      latex.ask = {
        open: () => view.sciribeAsk?.open(),
        blocked: () => (view.sciribeAsk ? offline.ask : tx("editor.word_editor.not_ready_yet")),
        keys: () => keys.bindings["ai.ask"],
      };
      view.sciribePastePlain = () => pastePlain(latex, (action) => onAction?.(action));
      latexMenu = createContextMenu(latex, (action) => onAction?.(action));
      latexKeysOff = latexShortcuts(view, keys);
      // Pasted and dropped images (Phase 5 step 1b), once per LaTeX editor.
      if (!view.sciribeImages) view.sciribeImages = attachLatexImages(view);
      // The maths keyboard with the cursor in maths (Phase 5 step 4a-4), once per editor.
      if (CM && !view.sciribeMathKeyboard) view.sciribeMathKeyboard = attachMathKeyboard(view, CM);
      // The preamble folds away (PLAN.md §2.3), once per LaTeX editor.
      if (CM && !view.sciribePreamble) view.sciribePreamble = attachPreambleFold(view, CM);
      if (foldWhenAttached) requestAnimationFrame(() => view.sciribePreamble?.fold());
      foldWhenAttached = false;
      // Pending changes (PLAN.md §2.4, step 10a), once per LaTeX editor.
      if (CM && !view.sciribeChanges) {
        view.sciribeChanges = attachLatexChanges(view, CM, {
          onChange: () => onLatexChanges?.(),
          onDecided: (decided) => onDecided?.(decided),
          onDeciding: (decision) => view.sciribeComments?.deciding(decision),
        });
        view.sciribeChanges.setTracking(...latexTracking);
        // Comments (PLAN.md §2.4, step 8a-2): the same cards as the Word view's.
        view.sciribeComments = attachLatexComments(view, CM, commentStore, {
          onChange: () => onLatexChanges?.(),
          onCite: (id, index) => onAction?.(`cite_insert:${id}:${index}`),
          onOpenDoi: (doi) => onAction?.(`open_doi:${doi}`),
          onRemove: (id, index) => onAction?.(`cite_remove:${id}:${index}`),
          onReplace: (id, index, to) => onAction?.(`cite_replace:${id}:${index}:${to}`),
          changes: view.sciribeChanges,
          references: () => references,
          refLog: () => view.sciribeRefLog,
        });
        // The references removed here, for Undo (ref_log.js).
        const refLog = (view.sciribeRefLog = latexRefLog(CM));
        // The outline marks the section holding the LaTeX view's cursor.
        view.dispatch({
          effects: CM.StateEffect.appendConfig.of([
            refLog.extension,
            CM.EditorView.updateListener.of((u) => {
              if (u.selectionSet || u.docChanged) outline?.render();
              if (u.docChanged) sendUses();
              if (u.docChanged) assets.refreshSoon(); // the Assets tab (step 5c)
              for (const tr of u.transactions) {
                const own = tr.isUserEvent("delete.cite") || tr.isUserEvent("edit.cite") || tr.effects.some((e) => e.is(refLog.clear));
                if (!own) reportLog(tr.startState.field(refLog.field, false) || [], tr.state.field(refLog.field, false) || []);
              }
            }),
          ]),
        });
      }
      // Citation keys completed inside \cite{…} (PLAN.md §3), once per LaTeX editor.
      if (CM && !view.sciribeCite) {
        view.sciribeCite = attachCiteCompletion(view, CM, () => references);
        // Its citations lead to their references, as chips do (step 4).
        attachCiteLinks(view, CM, { tip: citeTip, onShow: (keys) => onAction?.(`show_reference:${keys.join(",")}`) });
        // A \bibliographystyle naming another style is ignored, and marked so.
        view.sciribeStyleNote = attachStyleNote(view, CM, () => refsInfo?.bst || "");
      }
      view.sciribePickCitation = () => {
        citeTarget = view;
        const rect = view.coordsAtPos(view.state.selection.main.head) || view.dom.getBoundingClientRect();
        picker.open(rect);
      };
      // The AI toolbar and Ask (PLAN.md §2.4, step 10b), once per LaTeX editor.
      if (CM && !view.sciribeAI) {
        view.sciribeAI = attachLatexAI(view, CM, view.sciribeChanges);
        view.sciribeAsk = createAskBox(view.sciribeAI.askHost, {
          onSend: (data) => onAsk?.(data),
          onRefused: (why) => onAsk?.({ refused: why }),
          blocked: () => offline.ask,
          onOpened: () => view.sciribeToolbar?.hide(),
        });
        view.sciribeToolbar = createSelectionToolbar(
          view.sciribeAI.toolbarHost(() => view.sciribeAsk.isOpen()),
          (action) => (action === "ask" ? view.sciribeAsk.open() : onAction?.(action)),
        );
        view.sciribeToolbar.setOffline(offline);
        view.sciribeToolbar.setNotes(notes);
      }
      // Edit chart beside a chart's \includegraphics line (step 6b-2), once per editor.
      if (CM && !view.sciribeCharts) {
        view.sciribeCharts = true;
        attachLatexCharts(view, CM, {
          edit: async (ref, done) => {
            const chart = await chartOf(ref);
            if (!chart) return showToast(tx("editor.word_editor.this_chart_s_data_isn"));
            if (document.querySelector(".sc-chart-dialog")) return;
            openChartDialog({ chart, onInsert: done, onClose: () => view.focus() });
          },
        });
      }
      // The opening fields' buttons (PLAN.md §2.2.2), once per LaTeX editor.
      if (CM && !view.sciribeFields) {
        view.sciribeFields = attachLatexFields(view, CM, {
          fields,
          authors: () => {
            let found = null;
            editor.state.doc.forEach((node) => {
              if (node.type.name === "authors") found = { data: node.attrs.data, source: node.attrs.source };
            });
            return found;
          },
          onFieldAction: (action) => onFieldAction?.(action),
          references: () => ({
            name: refsInfo.name,
            cites: (body) => citations.citesAny([...body.matchAll(/\\[A-Za-z]*cite[A-Za-z]*\*?\s*(?:\[[^\]]*\]\s*){0,2}\{[^}]*\}/g)].map((m) => m[0])),
            latex: () =>
              `\\renewcommand{\\${refsInfo.refname}}{${refsInfo.heading.replace(/([&%$#_])/g, "\\$1")}}\n\\bibliographystyle{${refsInfo.bst}}\n\\bibliography{references}`,
          }),
        });
      }
    },
    // An Insert menu action in the LaTeX view (only those in LATEX_COMMANDS).
    latexCommand(action) {
      if (!latexView || !LATEX_COMMANDS[action]) return;
      LATEX_COMMANDS[action](latexView);
      latexView.focus();
    },
    // The LaTeX view opened: its preamble starts folded. After the new text arrives.
    foldPreamble() {
      if (!latexView?.sciribePreamble) foldWhenAttached = true;
      else requestAnimationFrame(() => latexView.sciribePreamble.fold());
    },
    // A block opened from the Word view (a double-click): its lines selected and in view;
    // for an inline piece, the piece (the index-th with that source in those lines).
    revealLatexLines(first, last, piece = null, index = 0) {
      const show = () => {
        if (!latexView) return;
        const doc = latexView.state.doc;
        if (first < 1 || first > doc.lines) return;
        let from = doc.line(first).from;
        let to = doc.line(Math.min(last, doc.lines)).to;
        if (piece) {
          const text = doc.sliceString(from, to);
          let at = -1;
          for (let n = 0; n <= index; n++) {
            at = text.indexOf(piece, at + 1);
            if (at < 0) break;
          }
          if (at >= 0) {
            from += at;
            to = from + piece.length;
          }
        }
        latexView.dispatch({ selection: { anchor: from, head: to }, effects: CM.EditorView.scrollIntoView(from, { y: "center" }) });
        latexView.focus();
      };
      requestAnimationFrame(() => requestAnimationFrame(show));
    },
    // The toolbar's styles and marks in the LaTeX view (latex_format.js).
    latexHeading(level) {
      if (!latexView) return false;
      const done = setLatexHeading(latexView, level);
      latexView.focus();
      return done;
    },
    latexMark(mark) {
      if (!latexView) return false;
      const done = toggleLatexMark(latexView, mark);
      latexView.focus();
      return done;
    },
    latexColour(kind, name) {
      if (!latexView) return false;
      const done = setLatexColour(latexView, kind, name);
      latexView.focus();
      return done;
    },
    latexList(kind) {
      if (!latexView) return false;
      const done = toggleLatexList(latexView, kind);
      latexView.focus();
      return done;
    },
    latexAlign(value) {
      if (!latexView) return false;
      const done = setLatexAlign(latexView, value);
      latexView.focus();
      return done;
    },
    // The Edit menu's Cut, Copy, Paste and Select all, in the view that is shown.
    edit(command) {
      const target = latexShown() ? latex : word;
      runEdit(target, command, (action) => onAction?.(action));
      setTimeout(() => target.focusNow(), 0); // the menu takes the focus after the click
    },
    destroy: () => {
      clearTimeout(timer);
      clearTimeout(statsTimer);
      document.removeEventListener("keydown", onUndoKeys);
      toolbar.destroy();
      askBox.destroy();
      contextMenu.destroy();
      comments.destroy();
      latexMenu?.destroy();
      latexKeysOff?.();
      editor.destroy();
    },
  };
}
