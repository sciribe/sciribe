// The paper's opening fields in the Word view (PLAN.md §2.2.2): the title, the
// abstract and the keywords sit at the top, in that order, each at most once. Their
// names come from the template definition, through `fields`:
//   { title: { name, labelText, placeholder, latex }, abstract: { … }, keywords: { …, maxItems, limitNote } }
// labelText ("Abstract—") starts a new field as ordinary text with the fieldLabel
// mark: the user may retype or delete it, and the PDF prints what they wrote.
// Keywords are chips: typed text becomes chips at Enter, a comma, or on leaving.
// Hovering a field shows its name with ✕ to remove it; a removed field leaves a
// "+ Abstract" button at the right edge of the page, in its place, to put it back.

import { Extension, Mark, Node } from "@tiptap/core";
import { Plugin, PluginKey, Selection, TextSelection } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import { toolbarTips } from "./tooltips.js";
import { countWords, fieldText } from "./words.js";
import { NO_TRACK } from "./track_edits.js";

import { tx } from "./text.js";
export const FIELD_TYPES = ["title", "authors", "abstract", "keywords"];
const isField = (node) => !!node && FIELD_TYPES.includes(node.type.name);

// The document: the fields first, then the body. Body blocks can't go above them.
export const FieldDocument = Node.create({
  name: "doc",
  topNode: true,
  content: "title? authors? abstract? keywords? block+ references?",
  // The comments' data (comments.js); their passages carry comment marks.
  // referenceLog: the changes to the references made in this view, for Undo (ref_log.js); not saved.
  addAttributes: () => ({ comments: { default: [], rendered: false }, referenceLog: { default: [], rendered: false } }),
});

// A field's label, in the template's label style. Typing after it is plain text;
// typing over a selected label ("Abstract—" → "Summary:") keeps it a label.
export const FieldLabel = Mark.create({
  name: "fieldLabel",
  inclusive: false,
  parseHTML: () => [{ tag: "span[data-field-label]" }],
  renderHTML: () => ["span", { "data-field-label": "", class: "sc-field-label" }, 0],
  addProseMirrorPlugins() {
    const type = this.type;
    let labelEnd = null; // where a label being retyped ends: typing there continues it
    return [
      new Plugin({
        key: new PluginKey("sciribeFieldLabel"),
        view: () => ({
          update(view) {
            if (view.state.selection.from !== labelEnd || !view.state.selection.empty) labelEnd = null;
          },
        }),
        props: {
          handleTextInput(view, from, to, text) {
            const { doc } = view.state;
            let retype = from === to && from === labelEnd;
            if (retype) {
              // A label ends with ":" or a dash (and a space): what follows is text.
              const $from = doc.resolve(from);
              const before = doc.textBetween($from.start(), from);
              if (/[:—–]\s+$/.test(before) || (/[:—–]$/.test(before) && text !== " ")) retype = false;
            }
            if (from !== to && doc.rangeHasMark(from, to, type)) {
              retype = true;
              doc.nodesBetween(from, to, (node) => {
                if (node.isText && !type.isInSet(node.marks)) retype = false;
              });
            }
            if (!retype) return false;
            const tr = view.state.tr.insertText(text, from, to);
            tr.addMark(from, from + text.length, type.create());
            labelEnd = from + text.length;
            view.dispatch(tr);
            return true;
          },
        },
      }),
    ];
  },
});

export function fieldNodes(fields, onAction = () => {}, ai = null) {
  // The authors (PLAN.md §2.2.2): data, not text. Cards laid out as the template
  // prints them; clicking one, or "+ Add author", opens the form (in Python).
  const Authors = Node.create({
    name: "authors",
    atom: true,
    selectable: false,
    addAttributes: () => ({
      data: {
        default: { authors: [], affiliations: [] },
        parseHTML: (el) => JSON.parse(el.getAttribute("data-authors") || "{}"),
        renderHTML: (attrs) => ({ "data-authors": JSON.stringify(attrs.data) }),
      },
      source: { default: "" },
    }),
    parseHTML: () => [{ tag: "div[data-field=authors]" }],
    renderHTML: ({ HTMLAttributes }) => ["div", { ...HTMLAttributes, "data-field": "authors" }],
    addNodeView: () => authorsView(fields, onAction),
  });
  const Title = Node.create({
    name: "title",
    content: "inline*",
    defining: true,
    parseHTML: () => [{ tag: "div[data-field=title]" }],
    renderHTML: ({ HTMLAttributes }) => ["div", { ...HTMLAttributes, "data-field": "title" }, 0],
    addNodeView: () => fieldView("title", fields, ai),
  });
  const Abstract = Node.create({
    name: "abstract",
    content: "paragraph+",
    defining: true,
    parseHTML: () => [{ tag: "div[data-field=abstract]" }],
    renderHTML: ({ HTMLAttributes }) => ["div", { ...HTMLAttributes, "data-field": "abstract" }, 0],
    addNodeView: () => fieldView("abstract", fields, ai),
  });
  const Keywords = Node.create({
    name: "keywords",
    content: "(text | keyword)*",
    marks: "fieldLabel insertion deletion comment", // a suggested chip is a tracked insertion
    defining: true,
    parseHTML: () => [{ tag: "div[data-field=keywords]" }],
    renderHTML: ({ HTMLAttributes }) => ["div", { ...HTMLAttributes, "data-field": "keywords" }, 0],
    addNodeView: () => fieldView("keywords", fields, ai),
  });
  return [Title, Authors, Abstract, Keywords, Keyword];
}

// One keyword, as a chip: dragged to reorder, ✕ to remove. Only in the keywords field.
const Keyword = Node.create({
  name: "keyword",
  group: "keywordItem",
  inline: true,
  atom: true,
  draggable: true,
  selectable: true,
  addAttributes: () => ({
    text: { default: "", parseHTML: (el) => el.getAttribute("data-keyword") || "" },
  }),
  parseHTML: () => [{ tag: "span[data-keyword]" }],
  renderHTML: ({ node }) => ["span", { "data-keyword": node.attrs.text }, node.attrs.text],
  addNodeView:
    () =>
    ({ node, editor, getPos }) => {
      const dom = document.createElement("span");
      dom.className = "sc-chip";
      dom.contentEditable = "false";
      dom.append(node.attrs.text);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "✕";
      remove.title = tx("editor.fields.remove", { text: node.attrs.text });
      remove.setAttribute("aria-label", remove.title);
      remove.addEventListener("mousedown", (e) => e.preventDefault());
      remove.addEventListener("click", () => {
        const pos = getPos();
        editor.view.dispatch(editor.state.tr.delete(pos, pos + 1));
        editor.view.focus();
      });
      dom.append(remove);
      return { dom, stopEvent: (e) => remove.contains(e.target) };
    },
});

const isLabel = (node) => node.marks.some((m) => m.type.name === "fieldLabel");
// Text typed at the start that ends like a label ("Keywords:", "Index Terms—").
const LABEL_END = /[:—–-]\s*$/;

// Turn the text typed in the keywords field into chips, splitting at commas. Text
// typed at the start (with no label left) that ends with ":" or a dash becomes the
// label. Returns the transaction, or null when there is nothing to turn.
function chipify(state, tr = state.tr, fields = {}) {
  let found = null;
  tr.doc.forEach((node, pos) => {
    if (node.type.name === "keywords") found = { node, pos };
  });
  if (!found) return null;
  const { node, pos } = found;
  const { schema } = state;
  const max = fields.keywords?.maxItems || Infinity;
  let chips = 0;
  node.forEach((child) => (chips += child.type.name === "keyword" ? 1 : 0));
  const hasLabel = node.childCount > 0 && isLabel(node.firstChild);
  // Each run of typed text is replaced on its own, so that only what was typed changes
  // (Track changes then sees the typed text become chips, PLAN.md §2.4). A chip keeps
  // the tracked-change mark the typed text had.
  const runs = [];
  let over = false;
  node.forEach((child, offset, index) => {
    if (child.type.name === "keyword" || isLabel(child)) return;
    const out = [];
    let text = child.text;
    const change = child.marks.filter((m) => m.type.name === "insertion");
    if (index === 0 && !hasLabel && LABEL_END.test(text.split(",")[0])) {
      const label = text.split(",")[0];
      out.push(schema.text(label, [schema.marks.fieldLabel.create()]));
      text = text.slice(label.length + 1);
    }
    for (const term of text.split(",").map((t) => t.trim()).filter(Boolean)) {
      if (chips >= max) {
        over = true;
        continue;
      }
      out.push(schema.nodes.keyword.create({ text: term }, null, change));
      chips++;
    }
    runs.push({ from: pos + 1 + offset, to: pos + 1 + offset + child.nodeSize, out });
  });
  if (!runs.length) return null;
  for (const run of runs.reverse()) tr.replaceWith(run.from, run.to, run.out);
  if (over && fields.keywords?.limitNote) showToast(fields.keywords.limitNote);
  return tr;
}

// Chips are made when the cursor leaves the field, and when a comma is typed.
export function keywordChips(fields) {
  return Extension.create({
    name: "sciribeKeywordChips",
    addProseMirrorPlugins: () => [
      new Plugin({
        key: new PluginKey("sciribeKeywordChips"),
        appendTransaction(transactions, _old, state) {
          if (!transactions.some((t) => t.docChanged || t.selectionSet)) return null;
          if (fieldAt(state.selection.$from)?.node.type.name === "keywords") return null;
          return chipify(state, state.tr, fields);
        },
        props: {
          handleTextInput(view, from, to, text) {
            if (text !== "," || fieldAt(view.state.doc.resolve(from))?.node.type.name !== "keywords") return false;
            const tr = chipify(view.state, view.state.tr.delete(from, to), fields);
            if (tr) view.dispatch(tr.setSelection(TextSelection.create(tr.doc, tr.mapping.map(to))).scrollIntoView());
            return true;
          },
        },
      }),
    ],
  });
}

// The small tag above a field, shown on hover: its name, the field's AI action
// (PLAN.md §2.4: ✦ Suggest title, or ↻ while its suggestion is unresolved; greyed
// with the reason until the paper is far enough) and ✕ to remove it.
function fieldTag(info, editor, getPos, key, ai) {
  const tag = document.createElement("span");
  tag.className = "sc-field-tag";
  tag.contentEditable = "false";
  tag.append(info.name);
  if (key === "abstract") {
    // Its words against the most it may have (PLAN.md §2.4): the paper's, the
    // template's, or 250.
    const count = document.createElement("span");
    count.className = "sc-field-count";
    tag.append(count);
    tag.refreshCount = (node) => {
      const most = info.maxWords || 0;
      count.hidden = !most;
      if (!most) return;
      const n = countWords(fieldText(node));
      count.textContent = `· ${n} / ${most} words`;
      count.classList.toggle("sc-field-count-off", n > most);
    };
  }
  if (key === "keywords") {
    // How many keywords against the most (the paper's, the template's, or 7);
    // suggested chips count too.
    const count = document.createElement("span");
    count.className = "sc-field-count";
    tag.append(count);
    tag.refreshCount = (node) => {
      const most = info.maxItems || 0;
      count.hidden = !most;
      if (!most) return;
      let n = 0;
      node.forEach((child) => (n += child.type.name === "keyword" ? 1 : 0));
      count.textContent = `· ${n} / ${most}`;
      count.classList.toggle("sc-field-count-off", n > most);
    };
  }
  if (ai) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "sc-field-ai";
    button.hidden = true;
    button.addEventListener("mousedown", (e) => e.preventDefault());
    button.addEventListener("click", () => {
      tag.refreshAI(); // the paper may have changed while the mouse rested here
      if (!button.hidden && button.getAttribute("aria-disabled") !== "true") ai.run(key);
    });
    tag.addEventListener("mouseenter", () => tag.refreshAI());
    tag.append(button);
    // The reason a greyed button is greyed, as the toolbar shows it: the window's own
    // tooltip is slow, and in the desktop window often doesn't show at all.
    tag.tips = toolbarTips(tag);
    tag.refreshAI = () => {
      const state = ai.tagState(key);
      button.hidden = !state;
      if (!state) return;
      button.textContent = state.label;
      button.title = state.why || state.title;
      button.setAttribute("aria-label", state.title);
      button.setAttribute("aria-disabled", state.why ? "true" : "false");
      button.classList.toggle("sc-field-ai-again", state.again);
    };
  }
  const remove = document.createElement("button");
  remove.type = "button";
  remove.textContent = "✕";
  remove.title = tx("editor.fields.remove_2", { value: info.name.toLowerCase() });
  remove.setAttribute("aria-label", remove.title);
  remove.addEventListener("mousedown", (e) => e.preventDefault());
  remove.addEventListener("click", () => removeField(editor, getPos(), info.name));
  tag.append(remove);
  return tag;
}

// A field with text: its tag, and the text.
function fieldView(key, fields, ai) {
  return ({ node, editor, getPos }) => {
    const info = fields[key] || { name: key };
    const dom = document.createElement("div");
    dom.className = `sc-field sc-field-${key}`;
    dom.dataset.field = key;
    if (node.attrs.id) dom.dataset.id = node.attrs.id;
    const tag = fieldTag(info, editor, getPos, key, ai);
    dom.append(tag);
    tag.refreshCount?.(node);
    dom.sciribeCount = (current) => tag.refreshCount?.(current);
    // The action's state depends on the whole paper: worked out when the tag shows.
    if (tag.refreshAI) dom.addEventListener("mouseenter", () => tag.refreshAI());
    const content = document.createElement("div");
    content.className = "sc-field-content";
    dom.append(content);
    return {
      dom,
      contentDOM: content,
      update(updated) {
        if (updated.type.name !== key) return false;
        if (updated.attrs.id) dom.dataset.id = updated.attrs.id;
        tag.refreshCount?.(updated);
        if (tag.refreshAI && dom.matches(":hover")) queueMicrotask(() => tag.refreshAI());
        return true;
      },
      stopEvent: (event) => tag.contains(event.target),
      ignoreMutation: (m) => m.type !== "selection" && !content.contains(m.target),
      destroy: () => tag.tips?.destroy(),
    };
  };
}

// The authors field: a card per author as IEEE lays them out (name, affiliation
// lines, email), "+ Add author", and cards dragged to reorder. Written by hand in
// the LaTeX view: a note with "Edit in LaTeX" and "Use the form again".
// onAction({ kind, index, data }): kind "author" (index -1 adds one), "latex", "form".
function authorsView(fields, onAction) {
  return ({ node, editor, getPos }) => {
    const info = fields.authors || { name: tx("editor.fields.authors") };
    const dom = document.createElement("div");
    dom.className = "sc-field sc-field-authors";
    dom.dataset.field = "authors";
    dom.contentEditable = "false";
    const body = document.createElement("div");
    dom.append(fieldTag(info, editor, getPos), body);
    let current = node;
    const el = (tag, className, text) => {
      const e = document.createElement(tag);
      if (className) e.className = className;
      if (text) e.textContent = text;
      return e;
    };
    const button = (text, title, action) => {
      const b = el("button", "sc-authors-button", text);
      b.type = "button";
      b.title = title;
      b.addEventListener("click", action);
      return b;
    };
    const setData = (data) => {
      const pos = getPos();
      editor.view.dispatch(editor.state.tr.setNodeMarkup(pos, undefined, { ...current.attrs, data }));
    };
    const draw = () => {
      body.replaceChildren();
      if (current.attrs.id) dom.dataset.id = current.attrs.id;
      const data = current.attrs.data || { authors: [], affiliations: [] };
      const ask = (kind, index = -1) => onAction({ kind, index, data });
      if (current.attrs.source) {
        const note = el("div", "sc-authors-hand");
        note.append(el("span", "", tx("editor.fields.authors_written_by_hand_in")));
        note.append(button(tx("editor.fields.edit_in_latex"), tx("editor.fields.show_them_in_the_latex"), () => ask("latex")));
        note.append(button(tx("editor.fields.use_the_form_again"), tx("editor.fields.replace_the_latex_with_the"), () => ask("form")));
        body.append(note);
        return;
      }
      const places = Object.fromEntries((data.affiliations || []).map((a) => [a.id, a]));
      const row = el("div", "sc-authors");
      let dragged = null;
      (data.authors || []).forEach((author, index) => {
        if (!author.name?.trim()) return;
        const card = el("div", "sc-author");
        card.title = tx("editor.fields.click_to_edit_drag_to");
        card.draggable = true;
        const name = el("div", "sc-author-name", author.name);
        // Only the details the paper's template prints (step 7a-2d-2).
        const printed = (k) => !fields.authors?.printed || fields.authors.printed.includes(k);
        if (printed("orcid") && author.orcid?.trim()) name.append(el("span", "sc-orcid", "iD"));
        // IEEE journals print a membership after the name (step 7c-1).
        if (printed("membership") && author.membership?.trim()) name.append(el("span", "sc-author-membership", `, ${author.membership.trim()}`));
        card.append(name);
        for (const id of printed("affiliations") ? author.affiliations || [] : []) {
          const place = places[id];
          if (!place) continue;
          for (const part of [place.department, place.organisation]) if (part?.trim()) card.append(el("div", "sc-author-place", part));
          const where = [place.city, place.country].filter((p) => p?.trim()).join(", ");
          if (where) card.append(el("div", "", where));
        }
        if (printed("email") && author.email?.trim()) card.append(el("div", "sc-author-email", author.email));
        card.addEventListener("click", () => ask("author", index));
        card.addEventListener("dragstart", (e) => {
          dragged = index;
          e.dataTransfer.effectAllowed = "move";
          e.dataTransfer.setData("text/plain", "");
        });
        card.addEventListener("dragover", (e) => {
          if (dragged === null) return;
          e.preventDefault();
          card.classList.add("sc-drop");
        });
        card.addEventListener("dragleave", () => card.classList.remove("sc-drop"));
        card.addEventListener("drop", (e) => {
          e.preventDefault();
          card.classList.remove("sc-drop");
          if (dragged === null || dragged === index) return;
          const authors = [...data.authors];
          const [moved] = authors.splice(dragged, 1);
          authors.splice(index, 0, moved);
          dragged = null;
          setData({ ...data, authors });
        });
        card.addEventListener("dragend", () => (dragged = null));
        row.append(card);
      });
      body.append(row);
      const max = info.maxItems;
      const count = (data.authors || []).filter((a) => a.name?.trim()).length;
      if (!max || count < max) {
        const add = button(tx("editor.fields.add_author"), tx("editor.fields.add_an_author"), () => ask("author", -1));
        add.classList.add("sc-add-author");
        body.append(add);
      } else if (info.limitNote) {
        body.append(el("div", "sc-authors-note", info.limitNote));
      }
    };
    draw();
    dom.sciribeDraw = draw; // drawn again when the template's fields change (7a-2d-2)
    return {
      dom,
      update(updated) {
        if (updated.type.name !== "authors") return false;
        current = updated;
        draw();
        return true;
      },
      stopEvent: () => true, // the cards and buttons handle their own clicks and drags
      ignoreMutation: () => true,
    };
  };
}

// Grey placeholder text in empty fields and in an empty body. Widgets, so they are
// never part of the text. After the abstract's label: "A short summary of the
// paper"; with the label deleted: "Abstract: a short summary of the paper".
export function fieldDecorations(fields, bodyHint) {
  const widget = (pos, className, text, side, key) =>
    Decoration.widget(
      pos,
      () => {
        const span = document.createElement("span");
        span.className = className;
        span.contentEditable = "false";
        span.textContent = text;
        return span;
      },
      { side, key, ignoreSelection: true },
    );
  return Extension.create({
    name: "sciribeFieldDecorations",
    addProseMirrorPlugins: () => [
      new Plugin({
        key: new PluginKey("sciribeFieldDecorations"),
        props: {
          decorations(state) {
            const out = [];
            const doc = state.doc;
            let body = [];
            doc.forEach((node, pos) => {
              const info = fields[node.type.name];
              if (node.type.name === "title") {
                if (node.content.size === 0) out.push(widget(pos + 1, "sc-ph", info?.placeholder || "", 1, "ph-title"));
              } else if (node.type.name === "keywords") {
                let rest = false;
                node.forEach((child) => (rest = rest || !isLabel(child)));
                if (!rest) {
                  const text = info?.placeholder || "";
                  const bare = node.content.size === 0 && info?.name;
                  const shown = bare ? `${info.name}: ${text.charAt(0).toLowerCase()}${text.slice(1)}` : text;
                  out.push(widget(pos + 1 + node.content.size, "sc-ph", shown, 1, "ph-keywords"));
                }
              } else if (node.type.name === "abstract") {
                const first = node.firstChild;
                let rest = "";
                first.forEach((child) => {
                  if (!child.marks.some((m) => m.type.name === "fieldLabel")) rest += child.textContent;
                });
                if (node.childCount === 1 && !rest) {
                  const text = info?.placeholder || "";
                  const bare = first.content.size === 0 && info?.name;
                  const shown = bare ? `${info.name}: ${text.charAt(0).toLowerCase()}${text.slice(1)}` : text;
                  out.push(widget(pos + 2 + first.content.size, "sc-ph", shown, 1, "ph-abstract"));
                }
              } else {
                body.push([node, pos]);
              }
            });
            // A removed field leaves "+ Field" in its place (PLAN.md §2.2.2).
            for (const [pos, keys] of missingFields(doc, fields)) out.push(addButtons(pos, keys, fields));
            // The start-up hint, while the body is one empty paragraph (PLAN.md §2.1).
            if (bodyHint && body.length === 1) {
              const [node, pos] = body[0];
              if (node.type.name === "paragraph" && node.content.size === 0) {
                out.push(widget(pos + 1, "sc-ph sc-ph-body", bodyHint, 1, "ph-body"));
              }
            }
            return DecorationSet.create(doc, out);
          },
        },
      }),
    ],
  });
}

// The field (title or abstract node) the selection starts in, with its position.
function fieldAt($pos) {
  if ($pos.depth < 1) return null;
  const node = $pos.node(1);
  return isField(node) ? { node, pos: $pos.before(1) } : null;
}
export const inField = (state) => !!fieldAt(state.selection.$from);

// Put the cursor at the start (dir 1) or end (dir -1) of the text next to `pos`;
// at the start of a field, after its label.
function moveTo(view, pos, dir) {
  const { doc } = view.state;
  let sel = Selection.findFrom(doc.resolve(pos), dir, true);
  if (!sel) return true;
  if (dir > 0) sel = afterLabel(doc, sel);
  view.dispatch(view.state.tr.setSelection(sel).scrollIntoView());
  return true;
}

// A cursor at the very start of text that opens with a label moves past the label.
function afterLabel(doc, sel) {
  const $pos = sel.$from;
  if (!sel.empty || $pos.parentOffset !== 0) return sel;
  let length = 0;
  for (let i = 0; i < $pos.parent.childCount; i++) {
    const child = $pos.parent.child(i);
    if (!child.marks.some((m) => m.type.name === "fieldLabel")) break;
    length += child.nodeSize;
  }
  return length ? TextSelection.create(doc, $pos.pos + length) : sel;
}

// Enter at the end of a paragraph or heading in the body makes a new paragraph. Left to
// itself, ProseMirror makes the first kind of block the document allows there, and at
// the end of the body that is the References section (block+ references?), which is
// taken away again at once while nothing is cited: Enter seemed to do nothing.
function newParagraph(view, empty) {
  const { state } = view;
  const { $from } = state.selection;
  const parent = $from.parent;
  const paragraph = state.schema.nodes.paragraph;
  if (!empty || $from.depth !== 1 || !["paragraph", "heading"].includes(parent.type.name)) return false;
  if ($from.parentOffset !== parent.content.size) return false; // inside the text: as usual
  const attrs = parent.type === paragraph ? { align: parent.attrs.align ?? null } : null;
  const tr = state.tr.split($from.pos, 1, [{ type: paragraph, attrs }]);
  const marks = state.storedMarks || ($from.parentOffset ? $from.marks() : null);
  if (marks) tr.ensureMarks(marks);
  view.dispatch(tr.scrollIntoView());
  return true;
}

// Keys that keep the fields in place: Enter in the title goes on to the next field
// or the text; Backspace and Delete never merge a field with what is next to it.
export const FieldKeys = Extension.create({
  name: "sciribeFieldKeys",
  addOptions: () => ({ fields: {} }),
  priority: 1050, // ahead of TipTap's own keymaps, after Sciribe's shortcuts
  addKeyboardShortcuts() {
    const view = () => this.editor.view;
    return {
      Enter: () => {
        const { state } = this.editor;
        const { $from, empty } = state.selection;
        const field = fieldAt($from);
        if (!field) return newParagraph(view(), empty);
        if (field.node.type.name === "title") return moveTo(view(), field.pos + field.node.nodeSize, 1);
        if (field.node.type.name === "keywords") {
          // Enter makes chips of what was typed; with nothing typed, it goes on.
          const tr = chipify(state, state.tr, this.options.fields);
          if (tr) {
            const end = field.pos + tr.doc.nodeAt(field.pos).nodeSize - 1;
            view().dispatch(tr.setSelection(TextSelection.create(tr.doc, end)).scrollIntoView());
            return true;
          }
          return moveTo(view(), field.pos + field.node.nodeSize, 1);
        }
        // The abstract: Enter on an empty last paragraph leaves it, as in a list.
        const abstract = field.node;
        const last = $from.index(1) === abstract.childCount - 1;
        if (empty && last && abstract.childCount > 1 && $from.parent.content.size === 0) {
          const end = field.pos + abstract.nodeSize;
          const tr = state.tr.delete($from.before(2), $from.after(2));
          const sel = Selection.findFrom(tr.doc.resolve(tr.mapping.map(end)), 1, true);
          if (sel) tr.setSelection(afterLabel(tr.doc, sel));
          view().dispatch(tr.scrollIntoView());
          return true;
        }
        return false;
      },
      Backspace: () => {
        const { state } = this.editor;
        const { $from, empty } = state.selection;
        if (!empty || $from.parentOffset !== 0) return false;
        const field = fieldAt($from);
        if (field) {
          if (field.node.type.name === "title") return true; // keeps an empty title a title
          if ($from.index(1) > 0) return false; // joins paragraphs inside the abstract
          return field.pos > 0 ? moveTo(view(), field.pos, -1) : true;
        }
        // The first body block after a field: an empty one goes, the field stays.
        if ($from.depth !== 1) return false;
        const index = $from.index(0);
        const before = index > 0 ? state.doc.child(index - 1) : null;
        if (!isField(before)) return false;
        const start = $from.before(1);
        const bodyBlocks = state.doc.childCount - index;
        if ($from.parent.content.size === 0 && bodyBlocks > 1) {
          const tr = state.tr.delete(start, $from.after(1));
          tr.setSelection(Selection.findFrom(tr.doc.resolve(start), -1, true) || tr.selection);
          view().dispatch(tr.scrollIntoView());
          return true;
        }
        return moveTo(view(), start, -1);
      },
      Delete: () => {
        const { state } = this.editor;
        const { $from, empty } = state.selection;
        if (!empty || $from.parentOffset !== $from.parent.content.size) return false;
        const field = fieldAt($from);
        if (!field) return false;
        if (field.node.type.name === "abstract" && $from.index(1) < field.node.childCount - 1) return false;
        return moveTo(view(), field.pos + field.node.nodeSize, 1);
      },
    };
  },
});

// Where a field goes: after the fields that come before it.
function fieldPosition(doc, key) {
  const rank = FIELD_TYPES.indexOf(key);
  let pos = 0;
  for (let i = 0; i < doc.childCount; i++) {
    const node = doc.child(i);
    if (!isField(node) || FIELD_TYPES.indexOf(node.type.name) > rank) break;
    pos += node.nodeSize;
  }
  return pos;
}

// An empty field with its label, as the "+" button puts it back.
function emptyField(schema, key, fields) {
  const type = schema.nodes[key];
  const label = fields[key]?.labelText;
  const text = label ? schema.text(label, [schema.marks.fieldLabel.create()]) : null;
  if (key === "authors") return type.create();
  if (key === "abstract") return type.create(null, schema.nodes.paragraph.create(null, text));
  return type.create(null, key === "keywords" ? text : null);
}

// A field the AI menu's Suggest title, abstract or keywords needs (PLAN.md §2.4): put
// back if the paper has none, where it goes, without moving the cursor. False when
// the template has no such field.
export function ensureField(view, key, fields) {
  if (!fields[key]) return false;
  let present = false;
  view.state.doc.forEach((node) => {
    if (node.type.name === key) present = true;
  });
  if (present) return true;
  const node = emptyField(view.state.schema, key, fields);
  const tr = view.state.tr.insert(fieldPosition(view.state.doc, key), node);
  view.dispatch(tr.setMeta(NO_TRACK, true)); // part of the AI's action, not an edit
  return true;
}

// The "+ Abstract" button: put a removed field back, empty with its label, in its
// place, with the cursor in it.
function addField(view, key, fields) {
  const { state } = view;
  const node = emptyField(state.schema, key, fields);
  const pos = fieldPosition(state.doc, key);
  const tr = state.tr.insert(pos, node);
  // The cursor at the end of the field's text: after its label.
  const end = pos + node.nodeSize - 1;
  const sel = Selection.findFrom(tr.doc.resolve(end), -1, true) || TextSelection.create(tr.doc, pos + 1);
  view.dispatch(tr.setSelection(sel).scrollIntoView());
  view.focus();
}

// The template's fields that are not in the document, grouped by where each would
// go: { pos: [key, …] }, in the template's order.
function missingFields(doc, fields) {
  const present = new Set();
  doc.forEach((node) => present.add(node.type.name));
  const groups = new Map();
  for (const key of FIELD_TYPES) {
    if (!fields[key] || present.has(key)) continue;
    const pos = fieldPosition(doc, key);
    groups.set(pos, [...(groups.get(pos) || []), key]);
  }
  return groups;
}

// A row of "+ Field" buttons at the right edge of the page, where the fields go.
function addButtons(pos, keys, fields) {
  return Decoration.widget(
    pos,
    (view) => {
      const row = document.createElement("div");
      row.className = "sc-field-add";
      row.contentEditable = "false";
      for (const key of keys) {
        const name = fields[key].name;
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = `+ ${name}`;
        button.title = tx("editor.fields.add", { value: name.toLowerCase() });
        // A field the venue requires, amber (step 7a-2d).
        if (fields[key].required) {
          button.classList.add("sc-required");
          button.title = tx("editor.fields.required_by_add", { value: fields[key].requiredBy || "the template", value_2: name.toLowerCase() });
        }
        button.addEventListener("mousedown", (e) => e.preventDefault());
        button.addEventListener("click", () => addField(view, key, fields));
        row.append(button);
      }
      return row;
    },
    { side: -1, key: `add-${keys.map((k) => k + (fields[k].required ? "!" : "")).join("-")}`, ignoreSelection: true, stopEvent: () => true },
  );
}

// The form's result (Python): the authors' data; `useForm` drops LaTeX written by hand.
export function setAuthors(editor, data, useForm = false) {
  let found = null;
  editor.state.doc.forEach((node, pos) => {
    if (node.type.name === "authors") found = { node, pos };
  });
  if (!found) return false;
  const attrs = { ...found.node.attrs, data, source: useForm ? "" : found.node.attrs.source };
  editor.view.dispatch(editor.state.tr.setNodeMarkup(found.pos, undefined, attrs));
  return true;
}

function removeField(editor, pos, name) {
  const node = editor.state.doc.nodeAt(pos);
  if (!isField(node)) return;
  // Removing a field is not a tracked change (Track changes tracks text, PLAN.md §2.4).
  const tr = editor.state.tr.delete(pos, pos + node.nodeSize).setMeta(NO_TRACK, true);
  editor.view.dispatch(tr);
  showToast(`${name} removed.`, tx("editor.fields.undo"), () => editor.chain().focus().undo().run());
}

// A short message at the bottom with one action, like the app's other notices.
let toastEl = null;
let toastTimer = 0;
export function showToast(text, actionLabel, onAction) {
  if (!toastEl) {
    toastEl = document.createElement("div");
    toastEl.className = "sc-toast";
    toastEl.setAttribute("role", "status");
    document.body.appendChild(toastEl);
  }
  toastEl.replaceChildren();
  const label = document.createElement("span");
  label.textContent = text;
  const action = document.createElement("button");
  action.type = "button";
  action.textContent = actionLabel;
  action.addEventListener("click", () => {
    toastEl.hidden = true;
    onAction();
  });
  toastEl.append(label);
  if (actionLabel) toastEl.append(action);
  toastEl.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (toastEl.hidden = true), 6000);
}
