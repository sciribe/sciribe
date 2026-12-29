// The maths keyboard in the LaTeX view (Phase 5 step 4a-4): with the cursor in maths
// (an equation, align…, \[ \], $…$ or \(…\)), a keyboard icon at the end of the maths'
// first line opens the same keyboard as the Word view's equation box (MathLive's). Its
// keys are typed as LaTeX at the cursor: \alpha, \frac{}{} with the cursor in the first
// braces; the few moving and deleting keys move and delete. Esc, the icon again, or the
// cursor leaving the maths closes it.

import "mathlive";
import { iconElement } from "./icons.js";

import { tx } from "./text.js";
const DISPLAY =
  /\\begin\{(equation|align|gather|multline|flalign|alignat|eqnarray|displaymath|math)(\*?)\}([\s\S]*?)\\end\{\1\2\}|(?<!\\)\\\[([\s\S]*?)\\\]/g;
const INLINE = /(?<![\\$])\$(?!\$)((?:[^$\n\\]|\\.)+?)\$|\\\(([\s\S]*?)\\\)/g;

/** The maths around `pos` in `text`: { from, to } (its inside) and `icon` (where the
 *  icon goes: the end of its first line, or after inline maths), or null. */
export function mathsAt(text, pos) {
  for (const m of text.matchAll(DISPLAY)) {
    const inner = m[3] ?? m[4];
    const to = m.index + m[0].length - (m[3] !== undefined ? `\\end{${m[1]}${m[2]}}`.length : 2);
    const from = to - inner.length;
    if (m.index > pos) break;
    if (pos >= from && pos <= to) {
      const lineEnd = text.indexOf("\n", m.index);
      return { from, to, icon: lineEnd < 0 || lineEnd > to ? from : lineEnd };
    }
  }
  for (const m of text.matchAll(INLINE)) {
    if (m.index > pos) break;
    const inner = m[1] ?? m[2];
    const from = m.index + (m[1] !== undefined ? 1 : 2);
    const to = from + inner.length;
    if (pos >= from && pos <= to) return { from, to, icon: m.index + m[0].length };
  }
  return null;
}

// MathLive's own names for a few symbols, as LaTeX writes them.
const OWN_NAMES = {
  exponentialE: "e",
  imaginaryI: "i",
  imaginaryJ: "j",
  differentialD: "\\mathrm{d}",
  capitalDifferentialD: "D",
  C: "\\mathbb{C}",
  N: "\\mathbb{N}",
  Q: "\\mathbb{Q}",
  R: "\\mathbb{R}",
  Z: "\\mathbb{Z}",
  biconditional: "\\leftrightarrow",
  roundimplies: "\\Rightarrow",
  larr: "\\leftarrow",
  rarr: "\\rightarrow",
  lrArr: "\\Leftrightarrow",
  omicron: "o",
  Colon: "::",
};

/** MathLive's LaTeX as LaTeX: its own symbol names replaced, a brace it leaves
 *  unopened (some keys' "#@^2}") dropped. */
export function standardLatex(latex) {
  let text = latex.replace(/\\([A-Za-z]+)(?![A-Za-z])/g, (all, name) => OWN_NAMES[name] ?? all);
  let depth = 0;
  let out = "";
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (ch === "\\" && i + 1 < text.length) {
      out += ch + text[++i];
      continue;
    }
    if (ch === "{") depth++;
    if (ch === "}") {
      if (!depth) continue;
      depth--;
    }
    out += ch;
  }
  return out;
}

/** A key's LaTeX as text and where the cursor goes: `#@` is the selection, `#?` and
 *  `#0`… blanks (empty, the cursor in the first; `#@` counts as one inside braces). */
export function keyText(latex, selected = "") {
  let text = "";
  let cursor = null;
  for (const part of standardLatex(latex).split(/(#[@?0-9])/)) {
    if (part === "#@") {
      if (!selected && cursor === null && text.endsWith("{")) cursor = text.length;
      text += selected;
    } else if (/^#[?0-9]$/.test(part)) {
      if (cursor === null) cursor = text.length;
    } else text += part;
  }
  // \alpha then x would read \alphax: a space after a command name.
  if (/\\[A-Za-z]+$/.test(text)) text += " ";
  return { text, cursor: cursor ?? text.length };
}

export function attachMathKeyboard(view, CM) {
  const keyboard = window.mathVirtualKeyboard;
  if (!keyboard) return null;
  let open = false;
  let maths = null; // the maths the cursor is in, for the cache
  let cached = { doc: null, head: -1, maths: null };
  const find = (state) => {
    const head = state.selection.main.head;
    if (cached.doc !== state.doc || cached.head !== head) {
      cached = { doc: state.doc, head, maths: mathsAt(state.doc.toString(), head) };
    }
    return cached.maths;
  };

  // Room under the text for the keyboard, so the cursor isn't hidden behind it.
  const makeRoom = () => {
    const height = open ? Math.round(keyboard.boundingRect?.height || 0) : 0;
    view.scrollDOM.style.paddingBottom = height ? `${height}px` : "";
    if (height) view.dispatch({ effects: CM.EditorView.scrollIntoView(view.state.selection.main.head, { y: "nearest", yMargin: 24 }) });
  };
  keyboard.addEventListener("geometrychange", () => open && makeRoom());
  const markButtons = () => {
    for (const b of view.dom.querySelectorAll(".sc-mathkb")) {
      b.classList.toggle("on", open);
      b.setAttribute("aria-pressed", String(open));
    }
  };
  const show = () => {
    open = true;
    keyboard.show({ animate: true });
    markButtons();
    view.focus();
  };
  const hide = () => {
    if (!open) return;
    open = false;
    keyboard.hide({ animate: true });
    markButtons();
    makeRoom();
  };
  keyboard.addEventListener("virtual-keyboard-toggle", () => {
    // Closed with its own key: the icon shows it.
    if (open && !keyboard.visible) {
      open = false;
      markButtons();
      makeRoom();
    }
  });

  class KeyboardButton extends CM.WidgetType {
    eq() {
      return true;
    }
    toDOM() {
      const b = document.createElement("button");
      b.type = "button";
      b.className = `sc-mathkb${open ? " on" : ""}`;
      b.title = tx("editor.latex_keyboard.maths_keyboard");
      b.setAttribute("aria-label", tx("editor.latex_keyboard.maths_keyboard"));
      b.setAttribute("aria-pressed", String(open));
      b.append(iconElement("keyboard", 16));
      b.addEventListener("mousedown", (event) => event.preventDefault()); // the cursor stays
      b.addEventListener("click", () => (open ? hide() : show()));
      return b;
    }
    ignoreEvent() {
      return true;
    }
  }
  const field = CM.StateField.define({
    create: () => CM.Decoration.none,
    update(value, tr) {
      if (!tr.docChanged && !tr.selection) return value;
      maths = find(tr.state);
      if (!maths) return CM.Decoration.none;
      return CM.Decoration.set([CM.Decoration.widget({ widget: new KeyboardButton(), side: 1 }).range(maths.icon)]);
    },
    provide: (f) => CM.EditorView.decorations.from(f),
  });

  // A key pressed: its LaTeX at the cursor, as typing (tracked when Track changes is on).
  const type = (latex) => {
    const { state } = view;
    const sel = state.selection.main;
    const { text, cursor } = keyText(latex, state.sliceDoc(sel.from, sel.to));
    view.dispatch({
      changes: { from: sel.from, to: sel.to, insert: text },
      selection: { anchor: sel.from + cursor },
      scrollIntoView: true,
      userEvent: "input.type",
    });
  };
  const move = (by) => {
    const sel = view.state.selection.main;
    const at = Math.max(0, Math.min(view.state.doc.length, (by < 0 ? sel.from : sel.to) + (sel.empty ? by : 0)));
    view.dispatch({ selection: { anchor: at }, scrollIntoView: true, userEvent: "select" });
  };
  const remove = (forward) => {
    const sel = view.state.selection.main;
    let { from, to } = sel;
    if (sel.empty) {
      if (forward) to = Math.min(view.state.doc.length, to + 1);
      else from = Math.max(0, from - 1);
    }
    if (from === to) return;
    view.dispatch({ changes: { from, to }, scrollIntoView: true, userEvent: forward ? "delete.forward" : "delete.backward" });
  };
  const COMMANDS = {
    insert: (latex) => typeof latex === "string" && type(latex),
    typedText: (latex) => typeof latex === "string" && type(latex),
    insertDecimalSeparator: () => type("."),
    addRowAfter: () => type(" \\\\\n"),
    commit: () => type("\n"), // its ↵ key: a new line
    deleteBackward: () => remove(false),
    deleteForward: () => remove(true),
    moveToPreviousChar: () => move(-1),
    moveToNextChar: () => move(1),
    undo: () => CM.undo(view),
    redo: () => CM.redo(view),
    // "\" on its keyboard starts a command name.
    switchMode: (mode, _before, after) => mode === "latex" && after && type(after),
  };
  keyboard.addEventListener("math-virtual-keyboard-command", (event) => {
    if (!open || !view.dom.isConnected) return;
    if (document.activeElement?.tagName === "MATH-FIELD") return; // the Word view's box
    let command = event.detail;
    if (typeof command === "string") {
      const wrapped = command.match(/^performWithFeedback\((\w+)\)$/);
      command = wrapped ? wrapped[1] : command;
    }
    if (Array.isArray(command) && command[0] === "performWithFeedback") command = command[1];
    const [name, ...args] = Array.isArray(command) ? command : [command];
    COMMANDS[name]?.(...args);
    view.focus();
  });

  const keys = CM.Prec.highest(
    CM.keymap.of([
      {
        key: "Escape",
        run: () => {
          if (!open) return false;
          hide();
          return true;
        },
      },
    ]),
  );
  const follow = CM.EditorView.updateListener.of((u) => {
    if (open && (u.selectionSet || u.docChanged) && !find(u.state)) hide();
    if (open && u.focusChanged && !u.view.hasFocus) {
      // Leaving the LaTeX view (keys on the keyboard keep its focus).
      setTimeout(() => {
        if (!view.hasFocus) hide();
      }, 150);
    }
  });
  view.dispatch({ effects: CM.StateEffect.appendConfig.of([field, keys, follow]) });
  return { hide, isOpen: () => open };
}
