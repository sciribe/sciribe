// Find and replace (PLAN.md §2.5.2): one bar for the Word view (TipTap) and the
// LaTeX view (CodeMirror). Every match is highlighted and counted while the bar
// is open; Replace all is one edit, so one undo takes it back.
//
// Each view has an "engine" with the same methods: find, show, reveal, replace,
// replaceAll, focus, listen. The bar decides which one to use from the view
// that is shown.

import { Plugin, PluginKey, TextSelection } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import { iconElement } from "./icons.js";
import { unfoldAround } from "./latex_fold.js";

import { tx } from "./text.js";
// ------------------------------------------------------------------ matching

// A global regular expression for the query, or null for an empty query.
// Throws (SyntaxError) for an invalid regular expression.
export function buildPattern(query, { matchCase = false, wholeWord = false, regex = false } = {}) {
  if (!query) return null;
  let source = regex ? query : query.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&");
  // Regular expressions are read as in most editors (VS Code, Overleaf), where
  // { and } may stand alone, as in \\cite{[^}]*}; the strict Unicode mode would
  // refuse that. Plain searches use it, for exact letter classes.
  const letter = regex ? "[\\w\\u00C0-\\uFFFF]" : "[\\p{L}\\p{N}_]";
  if (wholeWord) source = `(?<!${letter})(?:${source})(?!${letter})`;
  return new RegExp(source, `g${regex ? "" : "u"}${matchCase ? "" : "i"}`);
}

// Matches of `pattern` in `text`: [{ from, to, match }], empty matches left out.
export function findIn(text, pattern) {
  const out = [];
  for (const m of text.matchAll(pattern)) {
    if (m[0].length) out.push({ from: m.index, to: m.index + m[0].length, match: m });
  }
  return out;
}

// ---------------------------------------------------------------- Word view

const wordKey = new PluginKey("sciribeFind");

function wordPlugin() {
  return new Plugin({
    key: wordKey,
    state: {
      init: () => DecorationSet.empty,
      apply(tr, set) {
        const next = tr.getMeta(wordKey);
        return next !== undefined ? next : set.map(tr.mapping, tr.doc);
      },
    },
    props: { decorations: (state) => wordKey.getState(state) },
  });
}

// Matches inside each paragraph or heading. Text pending deletion and inline
// nodes (line breaks) are separators, so a match never runs across them.
function wordMatches(doc, pattern) {
  const out = [];
  doc.descendants((node, pos) => {
    if (!node.isTextblock) return true;
    let text = "";
    const at = [];
    node.forEach((child, offset) => {
      const start = pos + 1 + offset;
      if (child.isText && !child.marks.some((mark) => mark.type.name === "deletion")) {
        text += child.text;
        for (let i = 0; i < child.text.length; i++) at.push(start + i);
      } else {
        text += "\u0000";
        at.push(-1);
      }
    });
    for (const m of findIn(text, pattern)) out.push({ from: at[m.from], to: at[m.to - 1] + 1, match: m.match });
    return false;
  });
  return out;
}

function scrollToPos(view, pos) {
  const { node } = view.domAtPos(pos);
  const element = node.nodeType === 3 ? node.parentElement : node;
  element?.scrollIntoView?.({ block: "center", behavior: "auto" });
}

function wordEngine(editor) {
  if (!editor.sciribeFind) {
    editor.registerPlugin(wordPlugin());
    editor.sciribeFind = true;
  }
  const view = () => editor.view;
  return {
    find: (pattern) => wordMatches(editor.state.doc, pattern),
    selection: () => editor.state.selection,
    selectedText() {
      const { from, to } = editor.state.selection;
      return editor.state.doc.textBetween(from, to, "\n");
    },
    show(matches, current) {
      const decorations = matches.map((m, i) =>
        Decoration.inline(m.from, m.to, { class: i === current ? "sc-find-match sc-find-current" : "sc-find-match" }),
      );
      view().dispatch(editor.state.tr.setMeta(wordKey, DecorationSet.create(editor.state.doc, decorations)));
    },
    reveal(m) {
      view().dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, m.from, m.to)));
      scrollToPos(view(), m.from);
    },
    replace(m, text) {
      view().dispatch(editor.state.tr.insertText(text, m.from, m.to));
    },
    replaceAll(matches, textFor) {
      const tr = editor.state.tr;
      for (const m of [...matches].reverse()) tr.insertText(textFor(m), m.from, m.to);
      view().dispatch(tr);
    },
    focus: () => view().focus(),
    listen(callback) {
      editor.on("update", callback);
      return () => editor.off("update", callback);
    },
  };
}

// --------------------------------------------------------------- LaTeX view
// CM is NiceGUI's CodeMirror module: the same copy as the editor's, so its
// state fields and effects work in that editor.

function latexEngine(view, CM) {
  if (!view.sciribeFind) {
    const setMarks = CM.StateEffect.define();
    const field = CM.StateField.define({
      create: () => CM.Decoration.none,
      update(marks, tr) {
        marks = marks.map(tr.changes);
        for (const effect of tr.effects) if (effect.is(setMarks)) marks = effect.value;
        return marks;
      },
      provide: (f) => CM.EditorView.decorations.from(f),
    });
    const listeners = new Set();
    const onUpdate = CM.EditorView.updateListener.of((update) => {
      if (update.docChanged) for (const callback of listeners) callback();
    });
    view.dispatch({ effects: CM.StateEffect.appendConfig.of([field, onUpdate]) });
    view.sciribeFind = { setMarks, listeners };
  }
  const { setMarks, listeners } = view.sciribeFind;
  return {
    find: (pattern) => findIn(view.state.doc.toString(), pattern),
    selection: () => view.state.selection.main,
    selectedText() {
      const { from, to } = view.state.selection.main;
      return view.state.sliceDoc(from, to);
    },
    show(matches, current) {
      const marks = matches.map((m, i) =>
        CM.Decoration.mark({ class: i === current ? "sc-find-match sc-find-current" : "sc-find-match" }).range(m.from, m.to),
      );
      view.dispatch({ effects: setMarks.of(CM.Decoration.set(marks, true)) });
    },
    reveal(m) {
      unfoldAround(view, CM, m.from, m.to); // a match in the folded preamble shows
      view.dispatch({
        selection: { anchor: m.from, head: m.to },
        effects: CM.EditorView.scrollIntoView(m.from, { y: "center" }),
      });
    },
    replace(m, text) {
      view.dispatch({ changes: { from: m.from, to: m.to, insert: text }, userEvent: "input.replace" });
    },
    replaceAll(matches, textFor) {
      const changes = matches.map((m) => ({ from: m.from, to: m.to, insert: textFor(m) }));
      view.dispatch({ changes, userEvent: "input.replace.all" });
    },
    focus: () => view.focus(),
    listen(callback) {
      listeners.add(callback);
      return () => listeners.delete(callback);
    },
  };
}

// ---------------------------------------------------------------------- bar

function el(tag, className, attrs = {}) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "text") node.textContent = value;
    else node.setAttribute(key, value);
  }
  return node;
}

// `content`: an icon name ("icon:dismiss") or text (the Aa, ab| and .* toggles).
function button(className, content, title, onClick) {
  const icon = content.startsWith("icon:") ? content.slice(5) : null;
  const node = el("button", `sc-find-btn ${className}`, { type: "button", title, "aria-label": title });
  if (icon) node.append(iconElement(icon, 16));
  else node.textContent = content;
  node.addEventListener("mousedown", (e) => e.preventDefault()); // keep the focus in the box
  node.addEventListener("click", onClick);
  return node;
}

// word(): the TipTap editor; latex(): the CodeMirror view; latexShown(): which
// view is shown; CM: NiceGUI's CodeMirror module.
export function createFindBar(host, { word, latex, latexShown, CM }) {
  const options = { matchCase: false, wholeWord: false, regex: false };
  let engine = null;
  let engineKind = null;
  let unlisten = null;
  let matches = [];
  let current = -1;
  let pattern = null;
  let anchor = null; // where to look for the current match after an edit
  let message = "";

  // --- the bar
  const bar = el("div", "sc-find", { role: "search", "aria-label": tx("editor.find.find_and_replace") });
  const findRow = el("div", "sc-find-row");
  const replaceRow = el("div", "sc-find-row sc-find-replace-row");
  const expand = button("sc-find-expand", "icon:chevron_right", tx("editor.find.show_replace"), () => setReplace(!replaceShown()));
  const input = el("input", "sc-find-input", { type: "text", placeholder: tx("editor.find.find"), "aria-label": tx("editor.find.find"), spellcheck: "false" });
  const count = el("span", "sc-find-count", { "aria-live": "polite" });
  const previous = button("", "icon:arrow_up", tx("editor.find.previous_match"), () => move(-1));
  const next = button("", "icon:arrow_down", tx("editor.find.next_match"), () => move(1));
  const toggles = {
    matchCase: button("sc-find-toggle", "Aa", tx("editor.find.match_case"), () => toggle("matchCase")),
    wholeWord: button("sc-find-toggle", "ab|", tx("editor.find.whole_words_only"), () => toggle("wholeWord")),
    regex: button("sc-find-toggle", ".*", tx("editor.find.regular_expression_latex_view"), () => toggle("regex")),
  };
  const close = button("sc-find-close", "icon:dismiss", tx("editor.find.close_esc"), () => hide());
  const replaceInput = el("input", "sc-find-input", {
    type: "text",
    placeholder: tx("editor.find.replace_with"),
    "aria-label": tx("editor.find.replace_with"),
    spellcheck: "false",
  });
  const replaceOne = button("sc-find-action", tx("common.replace"), tx("editor.find.replace_this_match"), () => replaceCurrent());
  const replaceEvery = button("sc-find-action", tx("editor.find.replace_all"), tx("editor.find.replace_every_match"), () => replaceAll());
  findRow.append(expand, input, count, previous, next, toggles.matchCase, toggles.wholeWord, toggles.regex, close);
  replaceRow.append(el("span", "sc-find-spacer"), replaceInput, replaceOne, replaceEvery);
  bar.append(findRow, replaceRow);
  host.append(bar);
  bar.hidden = true;

  const replaceShown = () => !replaceRow.hidden;
  function setReplace(shown) {
    replaceRow.hidden = !shown;
    expand.replaceChildren(iconElement(shown ? "chevron_down" : "chevron_right", 16));
    expand.title = shown ? tx("editor.find.hide_replace") : tx("editor.find.show_replace");
    expand.setAttribute("aria-label", expand.title);
  }
  setReplace(false);

  // --- searching
  function useEngine() {
    const kind = latexShown() ? "latex" : "word";
    if (kind !== engineKind || !engine) {
      engine?.show([], -1);
      unlisten?.();
      const target = kind === "latex" ? latex() : word();
      engine = target ? (kind === "latex" ? latexEngine(target, CM) : wordEngine(target)) : null;
      engineKind = kind;
      unlisten = engine?.listen(() => {
        if (!bar.hidden) refresh(anchor ?? engine.selection().from);
        anchor = null;
      });
    }
    toggles.regex.hidden = kind !== "latex";
    return engine;
  }

  // Search again; the current match is the first one at or after `from`.
  function refresh(from = null) {
    const engine = useEngine();
    if (!engine) return;
    const regex = options.regex && engineKind === "latex";
    try {
      pattern = buildPattern(input.value, { ...options, regex });
      bar.classList.remove("sc-find-invalid");
    } catch {
      pattern = null;
      bar.classList.add("sc-find-invalid");
    }
    matches = pattern ? engine.find(pattern) : [];
    if (!matches.length) current = -1;
    else if (from !== null) {
      current = matches.findIndex((m) => m.from >= from);
      if (current < 0) current = 0;
    } else current = Math.min(Math.max(current, 0), matches.length - 1);
    engine.show(matches, current);
    showCount();
  }

  function showCount() {
    let text;
    if (bar.classList.contains("sc-find-invalid")) text = tx("editor.find.not_a_valid_pattern");
    else if (message) text = message;
    else if (!input.value) text = "";
    else if (!matches.length) text = tx("editor.find.no_results");
    else text = `${current + 1} of ${matches.length}`;
    count.textContent = text;
    count.classList.toggle("none", !message && !!input.value && !matches.length);
    const none = !matches.length;
    for (const b of [previous, next, replaceOne, replaceEvery]) b.disabled = none;
  }

  function move(step) {
    if (bar.hidden) return show(false);
    message = "";
    if (!matches.length) return showCount();
    current = (current + step + matches.length) % matches.length;
    engine.show(matches, current);
    engine.reveal(matches[current]);
    showCount();
  }

  function toggle(name) {
    options[name] = !options[name];
    toggles[name].classList.toggle("on", options[name]);
    toggles[name].setAttribute("aria-pressed", String(options[name]));
    message = "";
    refresh(matches[current]?.from ?? null);
    if (matches.length) engine.reveal(matches[current]);
  }

  function textFor(m) {
    if (!(options.regex && engineKind === "latex")) return replaceInput.value;
    const single = new RegExp(pattern.source, pattern.flags.replace("g", ""));
    return m.match[0].replace(single, replaceInput.value);
  }

  function replaceCurrent() {
    if (!matches.length) return;
    const m = matches[current];
    const text = textFor(m);
    message = "";
    anchor = m.from + text.length;
    engine.replace(m, text); // the engine's listener searches again
    if (matches.length) engine.reveal(matches[current]);
  }

  function replaceAll() {
    if (!matches.length) return;
    const n = matches.length;
    engine.replaceAll(matches, textFor);
    message = n === 1 ? tx("editor.find.replaced_1") : tx("editor.find.replaced", { n });
    showCount();
  }

  // --- opening and closing
  function show(withReplace) {
    const engine = useEngine();
    if (!engine) return;
    const wasHidden = bar.hidden;
    bar.hidden = false;
    if (withReplace) setReplace(true);
    // Selected text (one line) fills the box, but only when the bar opens: once
    // it is open, the selection is the current match.
    const selected = wasHidden ? engine.selectedText() : "";
    if (selected && !selected.includes("\n") && selected.length <= 200) {
      input.value = options.regex && engineKind === "latex" ? selected.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") : selected;
    }
    message = "";
    refresh(wasHidden ? engine.selection().from : (matches[current]?.from ?? null));
    if (wasHidden && matches.length && !selected) engine.reveal(matches[current]);
    const target = withReplace && input.value ? replaceInput : input;
    // From a menu, the menu takes the focus back while it closes: try again then.
    for (const delay of [0, 120, 320]) {
      setTimeout(() => {
        if (!bar.hidden && (delay === 0 || !bar.contains(document.activeElement))) {
          target.focus();
          target.select();
        }
      }, delay);
    }
  }

  function hide() {
    if (bar.hidden) return;
    bar.hidden = true;
    const m = matches[current];
    engine?.show([], -1);
    if (engine) {
      if (m) engine.reveal(m);
      engine.focus();
    }
    matches = [];
    current = -1;
  }

  input.addEventListener("input", () => {
    message = "";
    const engine = useEngine();
    refresh(engine ? Math.min(engine.selection().from, matches[current]?.from ?? Infinity) : null);
    if (matches.length) engine.reveal(matches[current]);
  });
  const onKey = (event, enter) => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      hide();
    } else if (event.key === "Enter") {
      event.preventDefault();
      enter(event);
    }
  };
  input.addEventListener("keydown", (e) => onKey(e, (ev) => move(ev.shiftKey ? -1 : 1)));
  replaceInput.addEventListener("keydown", (e) => onKey(e, () => replaceCurrent()));
  replaceInput.addEventListener("input", () => {
    message = "";
    showCount();
  });

  return {
    open: (withReplace = false) => show(withReplace),
    next: () => move(1),
    previous: () => move(-1),
    close: hide,
    // The view changed (Word ↔ LaTeX): search the one now shown.
    viewChanged() {
      message = "";
      if (bar.hidden) {
        engine?.show([], -1);
        engine = null;
        engineKind = null;
        unlisten?.();
        unlisten = null;
        return;
      }
      refresh(null);
    },
    destroy() {
      unlisten?.();
      bar.remove();
    },
  };
}
