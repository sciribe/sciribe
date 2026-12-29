// Spellcheck (PLAN.md Phase 8a): Sciribe's own, the same on every system, with Hunspell
// (compiled to WebAssembly, loaded the first time a paper needs it) and the dictionaries
// Sciribe ships in sciribe/assets/dictionaries/<language>/. The web engine's own
// spellcheck is off, so words aren't underlined twice.
//
// Misspelt words get a wavy red line once the cursor has left them; the right-click menu
// offers the dictionary's suggestions and Add to dictionary. Added words are kept by Python
// (state/dictionary.txt), one list for every language, and apply to all papers.

import { Plugin, PluginKey } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";

const BASE = "/sciribe-assets/dictionaries";
const SUGGESTIONS = 5;
// A word: letters and marks, with apostrophes or hyphens inside (l'algorithme, well-known).
const WORD = /[\p{L}\p{M}]+(?:['’\-][\p{L}\p{M}]+)*/gu;
// Part of a URL, an e-mail address, a file name or code: not checked. A full stop or colon
// counts only inside such a thing (example.com), not at the end of a sentence.
const NEXT_TO = /[\p{N}_@/\\]/u;
const JOINS = /[.:]/;
const ALNUM = /[\p{L}\p{N}]/u;
const inCode = (text, from, to) =>
  NEXT_TO.test(text[from - 1] || "") ||
  NEXT_TO.test(text[to] || "") ||
  (JOINS.test(text[from - 1] || "") && ALNUM.test(text[from - 2] || "")) ||
  (JOINS.test(text[to] || "") && ALNUM.test(text[to + 1] || ""));

const personal = new Set(); // the user's words, from Python
let factory = null;
const checkers = new Map(); // language code -> Promise<checker or null>

// Each view's checker, refreshed when the other adds a word.
const views = new Set();

export function setPersonalWords(words) {
  personal.clear();
  for (const word of words || []) personal.add(word);
}

function hunspell() {
  factory ??= import("hunspell-asm").then((m) => m.loadModule());
  return factory;
}

// The checker for a language, or null when Sciribe has no dictionary for it.
export function checkerFor(code) {
  if (!checkers.has(code)) {
    checkers.set(
      code,
      (async () => {
        try {
          const files = await Promise.all(
            ["aff", "dic"].map(async (ext) => {
              const reply = await fetch(`${BASE}/${code}/index.${ext}`);
              if (!reply.ok) throw new Error(`${reply.status}`);
              return new Uint8Array(await reply.arrayBuffer());
            }),
          );
          const f = await hunspell();
          const engine = f.create(f.mountBuffer(files[0], `${code}.aff`), f.mountBuffer(files[1], `${code}.dic`));
          return makeChecker(engine);
        } catch (error) {
          console.warn("Sciribe spellcheck: no dictionary for", code, error);
          return null;
        }
      })(),
    );
  }
  return checkers.get(code);
}

function makeChecker(engine) {
  const known = new Map(); // word -> misspelt?
  const misspelt = (word) => {
    if (word.length < 2) return false;
    if (word === word.toUpperCase()) return false; // an acronym: NASA, LLM
    if (personal.has(word) || personal.has(word.toLowerCase())) return false;
    const w = word.replace(/’/g, "'");
    if (known.has(w)) return known.get(w);
    let wrong = !engine.spell(w);
    // A hyphenated word the dictionary lacks is right when each part is.
    if (wrong && w.includes("-")) wrong = w.split("-").some((part) => part && !engine.spell(part));
    known.set(w, wrong);
    return wrong;
  };
  return {
    misspelt,
    suggest: (word) => engine.suggest(word.replace(/’/g, "'")).slice(0, SUGGESTIONS),
  };
}

// The misspelt words of a text: [{from, to, word}] with offsets into the text.
export function misspeltIn(text, checker) {
  const found = [];
  for (const m of text.matchAll(WORD)) {
    const from = m.index;
    const to = from + m[0].length;
    if (inCode(text, from, to)) continue;
    if (checker.misspelt(m[0])) found.push({ from, to, word: m[0] });
  }
  return found;
}

const KEY = new PluginKey("sciribeSpell");

// The Word view's spellcheck: a ProseMirror plugin with the underlines, and the API the
// right-click menu uses. `onAdd(word)` tells Python of a word added to the dictionary.
export function attachWordSpell(editor, { language, enabled, onAdd }) {
  let checker = null;
  let code = language;
  let on = enabled;
  let timer = 0;
  let typing = false; // the last change was typing: the word at the cursor waits

  const plugin = new Plugin({
    key: KEY,
    state: {
      init: () => DecorationSet.empty,
      apply(tr, set) {
        const next = tr.getMeta(KEY);
        if (next) return next;
        return tr.docChanged ? set.map(tr.mapping, tr.doc) : set;
      },
    },
    props: { decorations: (state) => KEY.getState(state) },
    view: () => ({
      update(view, prev) {
        if (view.state.doc !== prev.doc) {
          typing = true;
          schedule(400);
        } else if (typing && !view.state.selection.eq(prev.selection)) {
          typing = false; // the cursor moved on: check the word it left
          schedule(0);
        }
      },
      destroy: () => clearTimeout(timer),
    }),
  });
  editor.registerPlugin(plugin);
  views.add(() => schedule(0));

  function schedule(ms) {
    clearTimeout(timer);
    timer = setTimeout(run, ms);
  }

  function run() {
    if (editor.isDestroyed) return;
    const { state } = editor;
    const decorations = [];
    if (on && checker) {
      const head = typing ? state.selection.head : -1;
      state.doc.descendants((node, pos) => {
        if (node.type.spec.code) return false; // code blocks
        if (!node.isText) return true;
        if (node.marks.some((mark) => mark.type.spec.code)) return false;
        for (const w of misspeltIn(node.text, checker)) {
          const from = pos + w.from;
          const to = pos + w.to;
          if (head >= from && head <= to) continue; // still being typed
          decorations.push(Decoration.inline(from, to, { class: "sc-misspelt" }, { word: w.word }));
        }
        return false;
      });
    }
    editor.view.dispatch(state.tr.setMeta(KEY, DecorationSet.create(state.doc, decorations)).setMeta("addToHistory", false));
  }

  async function load() {
    checker = on ? await checkerFor(code) : null;
    schedule(0);
  }
  load();

  return {
    // The misspelt word at the cursor: {from, to, word, suggestions} or null.
    at() {
      if (!checker) return null;
      const head = editor.state.selection.head;
      const hit = KEY.getState(editor.state)
        .find(head, head)
        .find((d) => d.from <= head && head <= d.to);
      if (!hit) return null;
      const word = hit.spec.word;
      return { from: hit.from, to: hit.to, word, suggestions: checker.suggest(word) };
    },
    replace(hit, text) {
      // insertText keeps the word's formatting (bold, italic) and is tracked like typing.
      editor
        .chain()
        .focus()
        .command(({ tr }) => {
          tr.insertText(text, hit.from, hit.to);
          return true;
        })
        .run();
    },
    add(word) {
      personal.add(word);
      onAdd?.(word);
      for (const refresh of views) refresh(); // both views drop its underline
    },
    setLanguage(lang, enable) {
      code = lang;
      on = enable;
      load();
    },
    refresh: () => schedule(0),
  };
}

// The LaTeX view ---------------------------------------------------------------------------

// Commands whose arguments are names, keys, paths or code, not text.
const SKIP_ARGS = new Set([
  "cite", "citep", "citet", "citealp", "citealt", "citeauthor", "citeyear", "nocite", "parencite", "textcite",
  "autocite", "footcite", "ref", "eqref", "autoref", "cref", "Cref", "pageref", "nameref", "label", "end",
  "usepackage", "RequirePackage", "documentclass", "includegraphics", "input", "include", "url", "bibliography",
  "bibliographystyle", "addbibresource", "newcommand", "renewcommand", "providecommand", "newenvironment",
  "renewenvironment", "def", "setlength", "addtolength", "setcounter", "addtocounter", "hspace", "vspace",
  "pagestyle", "thispagestyle", "pagenumbering", "color", "definecolor", "hypersetup", "graphicspath",
  "lstinputlisting", "DeclareMathOperator", "newtheorem", "theoremstyle", "bibitem", "fontsize", "selectfont",
]);
// Commands whose first argument isn't text (the link, the colour); the rest is.
const FIRST_ARG_ONLY = new Set(["href", "textcolor", "colorbox"]);
// Environments that aren't text: maths, code, drawings. Skipped to their \end.
const SKIP_ENVS = new Set([
  "equation", "equation*", "align", "align*", "gather", "gather*", "multline", "multline*", "eqnarray",
  "eqnarray*", "flalign", "flalign*", "alignat", "alignat*", "math", "displaymath", "tikzpicture",
  "lstlisting", "verbatim", "verbatim*", "minted", "comment",
]);
// Environments' own arguments after their name: \begin{tabular}{lcr}, \begin{minipage}{0.5\linewidth}.
const ENV_ARGS = { tabular: 1, "tabular*": 2, tabularx: 2, array: 1, minipage: 1, wrapfigure: 2 };

// The stretches of a LaTeX source that are text to check: [[from, to], …]. The preamble,
// commands, comments, maths, code and the arguments above are left out.
export function latexTextRanges(text) {
  const out = [];
  const n = text.length;
  const body = text.indexOf("\\begin{document}");
  let i = body >= 0 ? body : 0;
  let start = i;
  const flush = (end) => end > start && out.push([start, end]);
  const until = (j, end) => {
    const k = text.indexOf(end, j);
    return k < 0 ? n : k + end.length;
  };
  const group = (j, open, close) => {
    let depth = 0;
    for (; j < n; j++) {
      const c = text[j];
      if (c === "\\") j++;
      else if (c === open) depth++;
      else if (c === close && --depth === 0) return j + 1;
    }
    return n;
  };
  const args = (j, most) => {
    let count = 0;
    for (;;) {
      let k = j;
      while (text[k] === " " || text[k] === "\t") k++;
      if (text[k] === "[") j = group(k, "[", "]");
      else if (text[k] === "{" && count < most) {
        j = group(k, "{", "}");
        count++;
      } else return j;
    }
  };
  while (i < n) {
    const c = text[i];
    if (c === "%") {
      flush(i);
      i = until(i, "\n");
      start = i;
    } else if (c === "$") {
      flush(i);
      const double = text[i + 1] === "$";
      i = until(i + (double ? 2 : 1), double ? "$$" : "$");
      start = i;
    } else if (c === "\\") {
      flush(i);
      const m = /^[A-Za-z@]+\*?/.exec(text.slice(i + 1, i + 41));
      if (!m) {
        const next = text[i + 1];
        i = next === "[" ? until(i + 2, "\\]") : next === "(" ? until(i + 2, "\\)") : i + 2;
      } else {
        const name = m[0].replace(/\*$/, "");
        let j = i + 1 + m[0].length;
        if (name === "begin") {
          const open = text.indexOf("{", j);
          const env = open === j ? text.slice(open + 1, text.indexOf("}", open)) : "";
          j = SKIP_ENVS.has(env) ? until(j, `\\end{${env}}`) : args(j, 1 + (ENV_ARGS[env] || 0));
        } else if (SKIP_ARGS.has(name)) j = args(j, 3);
        else if (FIRST_ARG_ONLY.has(name)) j = args(j, 1);
        i = j;
      }
      start = i;
    } else i++;
  }
  flush(n);
  return out;
}

// The LaTeX view's spellcheck: a CodeMirror field with the underlines, and the same API as
// the Word view's for the right-click menu. CM is NiceGUI's CodeMirror module.
export function attachLatexSpell(view, CM, { language, enabled, onAdd }) {
  let checker = null;
  let code = language;
  let on = enabled;
  let timer = 0;
  let typing = false;

  const setEffect = CM.StateEffect.define();
  const field = CM.StateField.define({
    create: () => CM.Decoration.none,
    update(set, tr) {
      for (const e of tr.effects) if (e.is(setEffect)) return e.value;
      return tr.docChanged ? set.map(tr.changes) : set;
    },
    provide: (f) => CM.EditorView.decorations.from(f),
  });
  const listener = CM.EditorView.updateListener.of((update) => {
    if (update.docChanged) {
      typing = true;
      schedule(400);
    } else if (typing && update.selectionSet) {
      typing = false;
      schedule(0);
    }
  });
  view.dispatch({ effects: CM.StateEffect.appendConfig.of([field, listener]) });
  const refresh = () => schedule(0);
  views.add(refresh);

  function schedule(ms) {
    clearTimeout(timer);
    timer = setTimeout(run, ms);
  }

  function run() {
    const ranges = [];
    if (on && checker) {
      const text = view.state.doc.toString();
      const head = typing ? view.state.selection.main.head : -1;
      for (const [from, to] of latexTextRanges(text)) {
        for (const w of misspeltIn(text.slice(from, to), checker)) {
          const a = from + w.from;
          const b = from + w.to;
          if (head >= a && head <= b) continue;
          ranges.push(CM.Decoration.mark({ class: "sc-misspelt", word: w.word }).range(a, b));
        }
      }
    }
    view.dispatch({ effects: setEffect.of(CM.Decoration.set(ranges, true)) });
  }

  async function load() {
    checker = on ? await checkerFor(code) : null;
    schedule(0);
  }
  load();

  return {
    at() {
      if (!checker) return null;
      const head = view.state.selection.main.head;
      let hit = null;
      view.state.field(field).between(head, head, (from, to, deco) => {
        if (from <= head && head <= to) hit = { from, to, word: deco.spec.word };
      });
      return hit && { ...hit, suggestions: checker.suggest(hit.word) };
    },
    replace(hit, text) {
      view.dispatch({ changes: { from: hit.from, to: hit.to, insert: text }, userEvent: "input.complete" });
      view.focus();
    },
    add(word) {
      personal.add(word);
      onAdd?.(word);
      for (const refresh of views) refresh(); // both views drop its underline
    },
    setLanguage(lang, enable) {
      code = lang;
      on = enable;
      load();
    },
    refresh: () => schedule(0),
    destroy() {
      clearTimeout(timer);
      views.delete(refresh);
    },
  };
}
