// The Assets tab in the LaTeX view (Phase 5 step 5c): the same list drawn from the
// LaTeX text. A click goes to the line; a caption, a theorem's name and a key edited
// here edit the LaTeX (a key renamed with every \ref to it); Remove from paper takes the
// environment's lines out; Insert writes a file's figure at the cursor. Changes go
// through the editor as typed ones, so Track changes marks them as it marks typing.

import { THEOREMS } from "./latex_structures.js";
import { figureLatex, insertLatexBlocks } from "./latex_images.js";
import { KEY, group, latexTargets } from "./xref.js";

import { tx } from "./text.js";
const REF = /\\(?:ref|autoref|cref|Cref|pageref|eqref|nameref)\{([^{}]*)\}/g;
const SPECIAL = /[&%$#_{}]/g;
const escapeText = (text) => text.replace(/\\/g, "").replace(SPECIAL, "\\$&").replace(/~/g, "").replace(/\^/g, "");
// Text Sciribe edits here: letters and escaped specials only, no commands or maths.
function plainText(latex) {
  const text = latex.replace(/\\([&%$#_{}])/g, "$1");
  return /[\\$~^]/.test(latex.replace(/\\[&%$#_{}]/g, "")) || /[{}]/.test(latex.replace(/\\[{}]/g, "")) ? null : text;
}

const ENV = /^\\begin\{([^{}]+)\}/;
const KIND_NAME = { figure: "a figure", table: "a table", equation: tx("editor.latex_assets.an_equation"), algorithm: tx("editor.latex_assets.an_algorithm") };

/** The LaTeX view's side of the tab, for the CodeMirror `view` and the paper's names. */
export function latexAssets(view, style) {
  const text = () => view.state.doc.toString();
  const all = () => latexTargets(text(), style);

  // A target as it is now: the same kind and place in order as when the row was drawn.
  function now(t) {
    const same = all().filter((x) => x.kind === t.kind);
    return same[t.ordinal] || null;
  }

  // The environment around a target: { env, from, to } (to: just after its \end{…}).
  function envOf(source, t) {
    const env = ENV.exec(source.slice(t.at))?.[1];
    if (!env) return null;
    const close = source.indexOf(`\\end{${env}}`, t.at);
    return { env, from: t.at, to: close < 0 ? source.length : close + `\\end{${env}}`.length };
  }

  // Where the caption's text is (figures, tables, algorithms), or a theorem's [name].
  function captionRange(source, t) {
    const range = envOf(source, t);
    if (!range) return null;
    if (t.kind === "statement") {
      const open = range.from + `\\begin{${range.env}}`.length;
      const name = /^\[([^\]]*)\]/.exec(source.slice(open));
      return name ? { from: open + 1, to: open + 1 + name[1].length, bracket: open } : { from: open, to: open, bracket: null };
    }
    const chunk = source.slice(range.from, range.to);
    const cap = /\\caption\{/.exec(chunk);
    if (!cap) return null;
    const g = group(chunk, cap.index + cap[0].length - 1);
    return g ? { from: range.from + cap.index + cap[0].length, to: range.from + g.end - 1 } : null;
  }

  function dispatch(changes, extra = {}) {
    view.dispatch({ changes, userEvent: "input", ...extra });
  }

  return {
    view: "latex",
    targets() {
      const list = all();
      const counts = {};
      for (const t of list) {
        t.ordinal = counts[t.kind] ?? 0;
        counts[t.kind] = t.ordinal + 1;
      }
      return list;
    },
    uses() {
      const out = new Map();
      for (const m of text().matchAll(REF)) {
        for (const key of m[1].split(",").map((k) => k.trim()).filter(Boolean)) out.set(key, (out.get(key) || 0) + 1);
      }
      return out;
    },
    inUse: (ref) => text().includes(ref),
    goTo(t) {
      const x = now(t);
      if (!x) return;
      view.dispatch({ selection: { anchor: x.at }, scrollIntoView: true });
      view.focus();
    },
    caption(t) {
      const source = text();
      const range = captionRange(source, t);
      if (!range) return null;
      return plainText(source.slice(range.from, range.to));
    },
    setCaption(t, value) {
      const x = now(t);
      if (!x) return;
      const source = text();
      const range = captionRange(source, x);
      if (!range) return;
      const insert = escapeText(value);
      if (t.kind === "statement") {
        // A theorem's name: [name] after \begin{theorem}, none when empty.
        if (range.bracket == null) {
          if (insert) dispatch({ from: range.from, insert: `[${insert}]` });
        } else if (!insert) dispatch({ from: range.bracket, to: range.to + 1, insert: "" });
        else dispatch({ from: range.from, to: range.to, insert });
        return;
      }
      dispatch({ from: range.from, to: range.to, insert });
    },
    // An equation's key here when it has one number (as in the Word view).
    keyEditable(t) {
      if (t.kind !== "equation") return true;
      return envOf(text(), t)?.env === "equation";
    },
    setKey(t, value) {
      const x = now(t);
      if (!x) return null;
      const key = value.trim();
      const old = x.key || "";
      if (key === old) return null;
      const what = t.kind === "statement" ? "A statement" : { table: "A table", equation: tx("editor.latex_assets.an_equation_2"), algorithm: tx("editor.latex_assets.an_algorithm_2") }[t.kind] || "A figure";
      if (!key) return old ? tx("editor.latex_assets.keeps_its_key_references_use", { what }) : null;
      if (!KEY.test(key)) return tx("editor.latex_assets.a_key_has_letters_digits");
      const owner = all().find((o) => o.key === key && o.at !== x.at);
      if (owner) {
        const name = owner.kind === "statement" ? `a ${(THEOREMS[owner.env]?.[0] || "statement").toLowerCase()}` : KIND_NAME[owner.kind] || tx("editor.latex_assets.the_section", { value: owner.text.slice(0, 40) });
        return tx("editor.latex_assets.is_already_the_key_of", { key, name });
      }
      const source = text();
      const changes = [];
      if (old) {
        const range = envOf(source, x);
        const label = new RegExp(`\\\\label\\{\\s*${old.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\s*\\}`).exec(source.slice(range.from, range.to));
        if (label) changes.push({ from: range.from + label.index, to: range.from + label.index + label[0].length, insert: `\\label{${key}}` });
        for (const m of source.matchAll(REF)) {
          const open = m.index + m[0].indexOf("{") + 1;
          let at = open;
          for (const part of m[1].split(",")) {
            if (part.trim() === old) {
              const lead = part.length - part.trimStart().length;
              changes.push({ from: at + lead, to: at + lead + old.length, insert: key });
            }
            at += part.length + 1;
          }
        }
      } else if (x.labelAt != null) {
        changes.push({ from: x.labelAt, insert: `${t.kind === "equation" ? " " : ""}\\label{${key}}` });
      } else return tx("editor.latex_assets.give_it_a_caption_first");
      dispatch(changes);
      return null;
    },
    // A figure's image file (<id>/<name>), for its thumbnail.
    imageRef(t) {
      const source = text();
      const range = envOf(source, t);
      const m = range && /\\includegraphics(?:\[[^\]]*\])?\{assets\/([^{}]+)\}/.exec(source.slice(range.from, range.to));
      return m ? m[1] : "";
    },
    // Remove from paper: the environment's lines, and one blank line around them.
    remove(t) {
      const x = now(t);
      if (!x) return;
      const source = text();
      const range = envOf(source, x);
      if (!range) return;
      const doc = view.state.doc;
      const first = doc.lineAt(range.from);
      const last = doc.lineAt(range.to);
      const whole = !source.slice(first.from, range.from).trim() && !source.slice(range.to, last.to).trim();
      const from = whole ? first.from : range.from;
      let to = whole ? Math.min(doc.length, last.to + 1) : range.to;
      if (whole && to < doc.length && !doc.lineAt(to).text.trim() && from > 0 && !doc.lineAt(from - 1).text.trim()) to = Math.min(doc.length, doc.lineAt(to).to + 1);
      dispatch({ from, to, insert: "" }, { userEvent: "delete" });
    },
    insertFile(ref, key) {
      const body = figureLatex(ref).replace("\\caption{}", key ? `\\caption{}\\label{${key}}` : "\\caption{}");
      insertLatexBlocks(view, body);
    },
  };
}
