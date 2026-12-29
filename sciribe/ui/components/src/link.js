// Links (PLAN.md §2.9 Links, Phase 5 step 8). A link is a mark holding its address:
// blue, underlined text. Insert → Link and ⌘K open a small box at the cursor with the
// address and the text (the selection's); a click in a link shows a bar under it with
// the address and Open, Edit and Remove. Links open in the system browser (Python),
// never in Sciribe. Adding or removing a link on text is formatting, so not tracked;
// new text typed for a link is tracked as text (track_edits.js does that).

import { getMarkRange, Mark } from "@tiptap/core";
import { Plugin, PluginKey, TextSelection } from "@tiptap/pm/state";

import { tx } from "./text.js";
export const LinkMark = Mark.create({
  name: "link",
  inclusive: false, // text typed at a link's end is not part of it
  addAttributes() {
    return { href: { default: "" } };
  },
  parseHTML() {
    return [{ tag: "a[href]", getAttrs: (el) => ({ href: el.getAttribute("href") || "" }) }];
  },
  renderHTML({ HTMLAttributes }) {
    return ["a", { href: HTMLAttributes.href, class: "sc-link", title: HTMLAttributes.href, rel: "noopener" }, 0];
  },
  addProseMirrorPlugins() {
    const editor = this.editor;
    return [
      new Plugin({
        key: new PluginKey("sciribeLinkBar"),
        // A click on a link never follows it inside the window.
        props: { handleDOMEvents: { click: (_view, event) => (event.target.closest?.("a.sc-link") ? (event.preventDefault(), false) : false) } },
        view: (view) => linkBar(editor, view),
      }),
    ];
  },
});

// An address as typed made one a browser opens: "example.org" → https://example.org,
// "a@b.org" → mailto:a@b.org. Empty when there is none.
export function normaliseAddress(text) {
  const address = (text || "").trim();
  if (!address) return "";
  if (/^[a-z][a-z0-9+.-]*:/i.test(address)) return address;
  if (/^[^\s@/]+@[^\s@/]+\.[^\s@/]+$/.test(address)) return "mailto:" + address;
  return "https://" + address.replace(/^\/+/, "");
}

// The link at the cursor: {from, to, href}, or null.
export function linkAt(state) {
  const type = state.schema.marks.link;
  const { $from, empty, from, to } = state.selection;
  const mark = type.isInSet($from.marks()) || ($from.nodeAfter && type.isInSet($from.nodeAfter.marks));
  if (!mark) return null;
  const range = getMarkRange($from, type, mark.attrs);
  if (!range || (!empty && (from < range.from || to > range.to))) return null;
  return { ...range, href: mark.attrs.href };
}

// Plain text of one paragraph only: the selection's text can be edited in the box;
// otherwise (several paragraphs, a footnote, maths) the link only goes on it.
function plainSelection(state) {
  const { from, to, $from, $to, empty } = state.selection;
  if (empty) return { text: "", plain: true };
  let plain = $from.sameParent($to) && $from.parent.inlineContent;
  state.doc.nodesBetween(from, to, (node) => {
    if (node.isInline && !node.isText) plain = false;
  });
  return { text: state.doc.textBetween(from, to, " ", " "), plain };
}

// Insert → Link / ⌘K, and the bar's Edit: the box at the cursor.
export function openLinkBox(editor) {
  const view = editor.view;
  const state = view.state;
  const existing = linkAt(state); // the cursor or a selection inside one link: edit it
  const range = existing ? { from: existing.from, to: existing.to } : { from: state.selection.from, to: state.selection.to };
  const selected = existing
    ? { text: state.doc.textBetween(range.from, range.to, " ", " "), plain: plainRange(state, range) }
    : plainSelection(state);
  const box = document.createElement("div");
  box.className = "sc-link-box";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-label", existing ? tx("editor.link.edit_link") : tx("editor.link.insert_link"));
  const field = (label, value, placeholder) => {
    const row = document.createElement("label");
    row.className = "sc-link-row";
    const name = Object.assign(document.createElement("span"), { textContent: label });
    const input = Object.assign(document.createElement("input"), { type: "text", value, placeholder, spellcheck: false });
    input.setAttribute("aria-label", label);
    row.append(name, input);
    box.appendChild(row);
    return input;
  };
  const address = field(tx("editor.link.address"), existing?.href || "", "https://…");
  const text = field(tx("editor.link.text"), selected.text, tx("editor.link.shown_as_address"));
  if (!selected.plain) {
    text.disabled = true;
    text.value = "";
    text.placeholder = tx("editor.link.the_selected_text");
  }
  const buttons = document.createElement("div");
  buttons.className = "sc-link-buttons";
  const cancel = Object.assign(document.createElement("button"), { type: "button", className: "btn", textContent: tx("common.cancel") });
  const ok = Object.assign(document.createElement("button"), { type: "button", className: "pri", textContent: existing ? tx("editor.link.update") : tx("common.insert") });
  buttons.append(cancel, ok);
  box.appendChild(buttons);
  const at = view.coordsAtPos(range.from);
  box.style.left = Math.max(8, Math.min(at.left, window.innerWidth - 380)) + "px";
  box.style.top = Math.min(at.bottom + 6, window.innerHeight - 160) + "px";
  document.body.appendChild(box);
  const refresh = () => {
    ok.disabled = !address.value.trim();
  };
  refresh();
  address.addEventListener("input", refresh);
  const close = () => {
    box.remove();
    document.removeEventListener("mousedown", outside, true);
    editor.commands.focus();
  };
  const outside = (event) => {
    if (!box.contains(event.target)) close();
  };
  const submit = () => {
    const href = normaliseAddress(address.value);
    if (!href) return;
    box.remove();
    document.removeEventListener("mousedown", outside, true);
    setLink(editor, range, href, selected.plain ? text.value : null, selected.text);
  };
  cancel.addEventListener("click", close);
  ok.addEventListener("click", submit);
  box.addEventListener("keydown", (event) => {
    event.stopPropagation();
    if (event.key === "Enter") {
      event.preventDefault();
      submit();
    } else if (event.key === "Escape") {
      event.preventDefault();
      close();
    }
  });
  // The address takes the focus; again a moment later, as a menu that has just closed
  // gives the focus back to where it was.
  const focus = () => box.isConnected && !box.contains(document.activeElement) && address.focus();
  setTimeout(() => {
    document.addEventListener("mousedown", outside, true);
    focus();
  }, 0);
  setTimeout(focus, 200);
}

function plainRange(state, range) {
  let plain = true;
  state.doc.nodesBetween(range.from, range.to, (node) => {
    if (node.isInline && !node.isText) plain = false;
  });
  return plain && state.doc.resolve(range.from).sameParent(state.doc.resolve(range.to));
}

// Put the link on: the text unchanged, the mark only (formatting, not tracked); new
// text replaces the range (tracked as text with Track changes on).
function setLink(editor, range, href, newText, oldText) {
  const { state } = editor.view;
  const type = state.schema.marks.link;
  const mark = type.create({ href });
  let tr = state.tr;
  const text = newText === null ? null : newText.trim() ? newText : range.from === range.to ? href : oldText;
  if (text === null || (text === oldText && range.from !== range.to)) {
    tr = tr.removeMark(range.from, range.to, type).addMark(range.from, range.to, mark);
    tr.setSelection(TextSelection.create(tr.doc, range.to));
  } else {
    const $from = state.doc.resolve(range.from);
    const marks = (range.from === range.to ? state.storedMarks || $from.marks() : $from.marksAcross(state.doc.resolve(range.to)) || $from.marks())
      .filter((m) => m.type !== type && !["insertion", "deletion", "comment"].includes(m.type.name));
    tr = tr.insertText(text, range.from, range.to);
    const end = range.from + text.length;
    tr = tr.removeMark(range.from, end, type);
    for (const m of marks) tr = tr.addMark(range.from, end, m);
    tr = tr.addMark(range.from, end, mark);
    tr.setSelection(TextSelection.create(tr.doc, tr.mapping.map(range.to)));
    tr.setStoredMarks([]);
  }
  editor.view.dispatch(tr.scrollIntoView());
  editor.commands.focus();
}

export function removeLink(editor) {
  const link = linkAt(editor.state);
  if (!link) return false;
  editor.view.dispatch(editor.state.tr.removeMark(link.from, link.to, editor.schema.marks.link));
  editor.commands.focus();
  return true;
}

// The bar under a link while the cursor is in it: the address, Open, Edit, Remove.
function linkBar(editor, view) {
  const bar = document.createElement("div");
  bar.className = "sc-link-bar";
  bar.setAttribute("role", "toolbar");
  bar.setAttribute("aria-label", tx("editor.link.link"));
  const address = Object.assign(document.createElement("span"), { className: "sc-link-address" });
  const button = (label, title, onPress) => {
    const b = Object.assign(document.createElement("button"), { type: "button", className: "sc-link-action", textContent: label, title });
    b.addEventListener("mousedown", (event) => {
      event.preventDefault();
      onPress();
    });
    return b;
  };
  let current = null;
  bar.append(
    address,
    button(tx("common.open"), tx("editor.link.open_the_link_in_your"), () => current && editor.sciribeOpenLink?.(current.href)),
    button(tx("editor.link.edit"), tx("editor.link.change_the_address_or_the"), () => {
      hide();
      openLinkBox(editor);
    }),
    button(tx("common.remove"), tx("editor.link.remove_the_link_keeping_the"), () => removeLink(editor)),
  );
  document.body.appendChild(bar);
  const hide = () => {
    bar.style.display = "none";
    current = null;
  };
  const update = () => {
    const state = view.state;
    const link = view.hasFocus() && state.selection.empty && editor.isEditable ? linkAt(state) : null;
    if (!link) return hide();
    current = link;
    address.textContent = link.href;
    address.title = link.href;
    const at = view.coordsAtPos(link.from);
    const rect = view.dom.getBoundingClientRect();
    if (at.bottom < rect.top || at.top > rect.bottom) return hide();
    bar.style.display = "flex";
    bar.style.left = Math.max(8, Math.min(at.left, window.innerWidth - bar.offsetWidth - 8)) + "px";
    bar.style.top = at.bottom + 4 + "px";
  };
  const onScroll = () => (current ? update() : null);
  const onBlur = () => setTimeout(update, 0);
  window.addEventListener("scroll", onScroll, true);
  view.dom.addEventListener("blur", onBlur);
  view.dom.addEventListener("focus", update);
  hide();
  return {
    update,
    destroy() {
      window.removeEventListener("scroll", onScroll, true);
      view.dom.removeEventListener("blur", onBlur);
      view.dom.removeEventListener("focus", update);
      bar.remove();
    },
  };
}

// ⌘K in the LaTeX view: the selection wrapped in \href{}{…}, the cursor in the
// address, or in \url{…} when it is itself an address. Wrapped, not replaced, so with
// Track changes on its text isn't deleted and typed again.
export function insertLatexLink(view) {
  const { from, to } = view.state.selection.main;
  const selected = view.state.sliceDoc(from, to);
  const url = /^(https?:\/\/|mailto:)\S+$/.test(selected);
  const open = url ? "\\url{" : "\\href{}{";
  const changes = [
    { from, insert: open },
    { from: to, insert: "}" },
  ];
  const anchor = url ? to + open.length + 1 : from + 6;
  view.dispatch({ changes, selection: { anchor }, scrollIntoView: true, userEvent: "input" });
}
