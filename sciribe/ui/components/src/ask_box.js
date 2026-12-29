// Ask (PLAN.md §2.4, mockup): a small box above the selection, or the cursor without
// one, to type a request. Enter or Send sends it; Esc or Cancel closes it and puts the
// selection back. The selection stays marked while the box is open: the desktop
// window's web engine (WebKit) clears it when the focus moves to the box.

import { askData, beginAsk, cancelPending, pendingRange } from "./pending.js";

import { tx } from "./text.js";
let counter = 0;

// What the box needs from an editor: the Word view's (here) or the LaTeX view's
// (latex_ai.js): mark the place, read it back when sent, put the selection back.
export function tiptapAskHost(editor) {
  return {
    editable: () => editor.isEditable,
    begin: (id) => beginAsk(editor, id),
    range: (id) => pendingRange(editor, id),
    data: (id) => askData(editor, id),
    cancel: (id) => cancelPending(editor, id),
    select: (range) => editor.chain().focus().setTextSelection({ from: range.from, to: range.to }).run(),
    coords: (pos) => editor.view.coordsAtPos(pos),
  };
}

export function createAskBox(host, { onSend, onRefused, blocked, onOpened }) {
  const box = document.createElement("div");
  box.className = "sc-ask-box";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-label", tx("editor.ask_box.ask_the_ai"));
  const label = Object.assign(document.createElement("span"), { className: "sc-ask-label", textContent: tx("editor.ask_box.ask") });
  const input = Object.assign(document.createElement("input"), { className: "sc-ask-input", type: "text" });
  input.setAttribute("aria-label", tx("editor.ask_box.your_request"));
  const send = Object.assign(document.createElement("button"), { type: "button", className: "pri", textContent: tx("editor.ask_box.send") });
  const cancel = Object.assign(document.createElement("button"), { type: "button", className: "btn", textContent: tx("common.cancel") });
  box.append(label, input, send, cancel);
  box.style.display = "none";
  document.body.appendChild(box);

  let id = null;

  const place = () => {
    const range = id && host.range(id);
    if (!range) return;
    const start = host.coords(range.from);
    if (!start) return;
    const width = Math.min(560, window.innerWidth - 16);
    box.style.width = `${width}px`;
    let top = start.top - box.offsetHeight - 10;
    if (top < 100) top = (host.coords(range.to) || start).bottom + 10;
    box.style.top = `${top}px`;
    box.style.left = `${Math.min(Math.max(8, start.left - 12), window.innerWidth - width - 8)}px`;
  };

  const close = (keepMark) => {
    if (!id) return;
    const range = host.range(id);
    if (!keepMark) {
      host.cancel(id);
      if (range) host.select(range);
    }
    id = null;
    box.style.display = "none";
  };

  const submit = () => {
    const request = input.value.trim();
    if (!request || !id) return;
    const data = host.data(id);
    close(true);
    if (data) onSend({ ...data, request });
  };

  send.addEventListener("click", submit);
  cancel.addEventListener("click", () => close(false));
  input.addEventListener("input", () => (send.disabled = !input.value.trim()));
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.isComposing) {
      event.preventDefault();
      submit();
    } else if (event.key === "Escape") {
      event.preventDefault();
      close(false);
    }
  });
  window.addEventListener("scroll", place, true);
  window.addEventListener("resize", place);

  return {
    open() {
      if (!host.editable()) return;
      const why = blocked?.();
      if (why) return onRefused?.(why);
      if (id) close(false);
      const begun = host.begin(`ask${++counter}`);
      if (!begun || begun.refused) return onRefused?.(begun?.refused || tx("editor.ask_box.place_the_cursor_in_the"));
      id = begun.id;
      input.value = "";
      send.disabled = true;
      box.style.display = "flex";
      onOpened?.();
      place();
      input.focus();
    },
    isOpen: () => Boolean(id),
    destroy() {
      window.removeEventListener("scroll", place, true);
      window.removeEventListener("resize", place);
      box.remove();
    },
  };
}
