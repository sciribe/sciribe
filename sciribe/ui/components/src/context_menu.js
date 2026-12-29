// The right-click menu of the Word and LaTeX views (PLAN.md §2.4): Cut, Copy,
// Paste and Paste as plain text; Accept change and Reject change with the cursor in a
// tracked change; Ask (also at the cursor, without a selection), New comment and Show
// in PDF. The other AI actions are in the toolbar that appears over selected text. It
// is our own menu because the desktop window (pywebview) removes the system's.
//
// The focus stays in the editor while the menu is open: the desktop window's
// web engine (WebKit) clears the text selection when the focus moves to a
// button. The arrow keys and Enter work the menu from the editor.

import { iconElement } from "./icons.js";

import { tx } from "./text.js";
const MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
const KEY = MAC ? "⌘" : `${tx("keys.ctrl")}+`;

// `target` adapts an editor: { dom, isEmpty(), focus(), pasteHTML(html), pasteText(text) }.
// pasteHTML may be left out (the LaTeX view pastes plain text); `ask`, { open(),
// blocked(), keys() }, only the Word view has.
export function createContextMenu(target, onAction) {
  const menu = document.createElement("div");
  menu.className = "sc-context-menu";
  menu.setAttribute("role", "menu");
  menu.setAttribute("aria-label", tx("editor.context_menu.edit_menu"));
  document.body.appendChild(menu);

  const isOpen = () => menu.style.display === "block";
  const close = () => {
    menu.style.display = "none";
    menu.replaceChildren();
  };
  const enabled = () => [...menu.querySelectorAll(".sc-cm-item:not(.sc-cm-disabled)")];
  const highlight = (button) => {
    for (const other of menu.querySelectorAll(".sc-cm-active")) other.classList.remove("sc-cm-active");
    button?.classList.add("sc-cm-active");
  };

  function item(label, { icon, shortcut = "", disabled, title, run }) {
    const button = document.createElement("button");
    button.type = "button";
    button.tabIndex = -1;
    button.className = "sc-cm-item";
    button.setAttribute("role", "menuitem");
    const mark = icon ? iconElement(icon, 16) : Object.assign(document.createElement("span"), { className: "sc-icon" });
    mark.classList.add("sc-cm-icon");
    button.appendChild(mark);
    const text = document.createElement("span");
    text.textContent = label;
    button.appendChild(text);
    const key = document.createElement("span");
    key.className = "sc-cm-key";
    key.textContent = shortcut;
    button.appendChild(key);
    if (disabled) {
      button.setAttribute("aria-disabled", "true");
      button.classList.add("sc-cm-disabled");
    }
    if (title) button.title = title;
    button.run = () => {
      close();
      run();
    };
    button.addEventListener("mousedown", (e) => e.preventDefault()); // keep the focus and selection
    button.addEventListener("mouseenter", () => !disabled && highlight(button));
    button.addEventListener("click", () => !disabled && button.run());
    menu.appendChild(button);
  }

  function open(x, y) {
    menu.replaceChildren();
    // A misspelt word under the cursor (spell.js): the dictionary's suggestions first.
    const misspelt = target.spell?.at();
    if (misspelt) {
      for (const text of misspelt.suggestions) item(text, { run: () => target.spell.replace(misspelt, text) });
      if (!misspelt.suggestions.length) item(tx("editor.context_menu.no_suggestions"), { disabled: true });
      item(tx("editor.context_menu.add_to_dictionary"), { icon: "book_add", run: () => target.spell.add(misspelt.word) });
      menu.appendChild(Object.assign(document.createElement("div"), { className: "sc-cm-sep" }));
    }
    const empty = target.isEmpty();
    const none = empty ? tx("editor.context_menu.select_text_first") : undefined;
    item(tx("editor.context_menu.cut"), { icon: "cut", shortcut: `${KEY}X`, disabled: empty, title: none, run: () => document.execCommand("cut") });
    item(tx("editor.context_menu.copy"), { icon: "copy", shortcut: `${KEY}C`, disabled: empty, title: none, run: () => document.execCommand("copy") });
    item(tx("editor.context_menu.paste"), { icon: "clipboard_paste", shortcut: `${KEY}V`, run: () => paste(target, onAction) });
    item(tx("editor.context_menu.paste_as_plain_text"), { icon: "", shortcut: keysLabel(target.plainKeys?.()), run: () => pastePlain(target, onAction) });
    const change = target.change?.at();
    if (change) {
      menu.appendChild(Object.assign(document.createElement("div"), { className: "sc-cm-sep" }));
      item(tx("editor.context_menu.accept_change"), { icon: "checkmark", shortcut: "", run: () => target.change.decide(change, true) });
      item(tx("editor.context_menu.reject_change"), { icon: "dismiss", shortcut: "", run: () => target.change.decide(change, false) });
    }
    if (target.ask) {
      menu.appendChild(Object.assign(document.createElement("div"), { className: "sc-cm-sep" }));
      const why = target.ask.blocked();
      item(tx("editor.context_menu.ask"), { icon: "bot", shortcut: keysLabel(target.ask.keys()), disabled: Boolean(why), title: why, run: () => target.ask.open() });
    }
    if (target.comment) {
      const why = target.comment.blocked();
      item(tx("editor.context_menu.new_comment"), { icon: "comment", shortcut: keysLabel(target.comment.keys()), disabled: Boolean(why), title: why, run: () => target.comment.start() });
    }
    // The cursor's place in the preview, scrolled to and flashed (Phase 9 step 9e).
    if (target.showInPdf) {
      menu.appendChild(Object.assign(document.createElement("div"), { className: "sc-cm-sep" }));
      item(tx("editor.context_menu.show_in_pdf"), { icon: "panel_right_expand", shortcut: keysLabel(target.showInPdf.keys()), run: () => onAction("show_in_pdf") });
    }

    menu.style.display = "block";
    const { offsetWidth: w, offsetHeight: h } = menu;
    menu.style.left = `${Math.min(x, window.innerWidth - w - 8)}px`;
    menu.style.top = `${Math.max(8, Math.min(y, window.innerHeight - h - 8))}px`;
  }

  const onContextMenu = (event) => {
    event.preventDefault();
    open(event.clientX, event.clientY);
  };
  // The Word view decides what a right-click selects, the same in every web engine
  // (WebKit selects the word under the pointer): inside the selection, it stays;
  // elsewhere, the cursor goes where the click is.
  const onRightDown = (event) => {
    if (event.button !== 2 || !target.placeAt) return;
    event.preventDefault();
    target.placeAt(event);
  };
  const onPointerDown = (event) => {
    if (isOpen() && !menu.contains(event.target)) close();
  };
  const onKey = (event) => {
    if (!isOpen()) return;
    const items = enabled();
    const index = items.indexOf(menu.querySelector(".sc-cm-active"));
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      const step = event.key === "ArrowDown" ? 1 : -1;
      highlight(items[index < 0 ? (step > 0 ? 0 : items.length - 1) : (index + step + items.length) % items.length]);
    } else if (event.key === "Enter" && index >= 0) {
      items[index].run();
    } else if (event.key === "Escape") {
      close();
    } else {
      close(); // any other key goes to the text as usual
      return;
    }
    event.preventDefault();
    event.stopPropagation();
  };

  target.dom.addEventListener("contextmenu", onContextMenu);
  target.dom.addEventListener("mousedown", onRightDown, true);
  document.addEventListener("mousedown", onPointerDown, true);
  document.addEventListener("keydown", onKey, true);
  window.addEventListener("blur", close);
  window.addEventListener("resize", close);
  // Close when the user scrolls, not on the editor's own scrolling (it scrolls
  // the caret into view right after a right-click moves it).
  window.addEventListener("wheel", close, { capture: true, passive: true });
  close();

  return {
    destroy() {
      target.dom.removeEventListener("contextmenu", onContextMenu);
      target.dom.removeEventListener("mousedown", onRightDown, true);
      document.removeEventListener("mousedown", onPointerDown, true);
      document.removeEventListener("keydown", onKey, true);
      window.removeEventListener("blur", close);
      window.removeEventListener("resize", close);
      window.removeEventListener("wheel", close, { capture: true });
      menu.remove();
    },
  };
}

const NAMED = ["Enter", "Tab", "Space", "Backspace", "Delete", "Escape", "Up", "Down", "Left", "Right"];

// "Mod+Shift+J" as the menus show it: ⇧⌘J on macOS, Ctrl+Shift+J elsewhere.
function keysLabel(text) {
  if (!text) return "";
  const parts = text.split("+");
  const key = parts.pop();
  const name = (p) => tx(`keys.${(p === "Mod" ? "Ctrl" : p).toLowerCase()}`);
  const named = (k) => (NAMED.includes(k) ? name(k) : k);
  if (!MAC) return [...parts.map(name), named(key)].join("+");
  const sign = { Shift: "⇧", Alt: "⌥", Mod: "⌘" };
  return ["Alt", "Shift", "Mod"].filter((p) => parts.includes(p)).map((p) => sign[p]).join("") + named(key);
}

// Paste from the clipboard through the editor's own paste handling, as ⌘V
// does. The web engine may refuse to let the page read the clipboard; then the
// keyboard shortcut is suggested instead.
async function paste(target, onAction) {
  try {
    target.focus();
    if (target.pasteHTML && navigator.clipboard.read) {
      for (const entry of await navigator.clipboard.read()) {
        if (entry.types.includes("text/html")) {
          target.pasteHTML(await (await entry.getType("text/html")).text());
          return;
        }
      }
    }
    target.pasteText(await navigator.clipboard.readText());
  } catch {
    onAction("paste_blocked");
  }
}

// Paste as plain text (P2): the clipboard's text, without its formatting.
export async function pastePlain(target, onAction) {
  try {
    target.focus();
    target.pasteText(await navigator.clipboard.readText());
  } catch {
    onAction("paste_blocked");
  }
}

// The Edit menu's Cut, Copy, Paste, Paste as plain text and Select all (command: cut,
// copy, paste, pastePlain, selectAll). Run in the click itself: the web engine lets only a user's action
// use the clipboard. The focus goes back to the editor first, which also puts
// its selection back.
export function runEdit(target, command, onAction) {
  target.focusNow();
  if (command === "cut" || command === "copy") document.execCommand(command);
  else if (command === "paste") paste(target, onAction);
  else if (command === "pastePlain") pastePlain(target, onAction);
  else if (command === "selectAll") target.selectAll();
}

// The Word view's editor (TipTap).
export function wordTarget(editor) {
  return {
    dom: editor.view.dom,
    isEmpty: () => editor.state.selection.empty,
    focus: () => editor.commands.focus(),
    focusNow: () => editor.view.focus(),
    selectAll: () => editor.commands.selectAll(),
    pasteHTML: (html) => editor.view.pasteHTML(html),
    pasteText: (text) => editor.view.pasteText(text),
    // A right-click: keep the selection if it is inside it, else the cursor goes there.
    placeAt(event) {
      const { clientX: x, clientY: y } = event;
      const { from, to, empty } = editor.state.selection;
      if (!empty) {
        const range = document.createRange();
        const start = editor.view.domAtPos(from);
        const end = editor.view.domAtPos(to);
        range.setStart(start.node, start.offset);
        range.setEnd(end.node, end.offset);
        const over = [...range.getClientRects()].some((r) => x >= r.left && x <= r.right && y >= r.top && y <= r.bottom);
        if (over) return editor.view.focus();
      }
      const hit = editor.view.posAtCoords({ left: x, top: y });
      editor.view.focus();
      if (hit) editor.commands.setTextSelection(hit.pos);
    },
  };
}

// The LaTeX view's editor (CodeMirror 6, NiceGUI's ui.codemirror).
export function latexTarget(view) {
  return {
    dom: view.contentDOM,
    isEmpty: () => view.state.selection.main.empty,
    focus: () => view.focus(),
    focusNow: () => view.focus(),
    selectAll: () => view.dispatch({ selection: { anchor: 0, head: view.state.doc.length } }),
    pasteText: (text) =>
      view.dispatch(view.state.replaceSelection(text), { userEvent: "input.paste", scrollIntoView: true }),
    // A right-click, as in the Word view: the selection stays if the click is inside it,
    // else the cursor goes there (so the menu knows the misspelt word under it).
    placeAt(event) {
      const pos = view.posAtCoords({ x: event.clientX, y: event.clientY });
      const { from, to, empty } = view.state.selection.main;
      view.focus();
      if (pos == null || (!empty && pos >= from && pos <= to)) return;
      view.dispatch({ selection: { anchor: pos } });
    },
  };
}
