// Quotation marks by the paper's language (Phase 8b): a typed " or ' becomes the
// language's mark, opening or closing by what comes before it. Backspace straight
// after turns it back into the plain character. The LaTeX view types plain quotes.
import { Plugin, PluginKey } from "@tiptap/pm/state";

const NBSP = "\u00a0";

// [opening double, closing double, opening single, closing single]
const MARKS = {
  en: ["“", "”", "‘", "’"],
  de: ["„", "“", "‚", "‘"],
  fr: ["«" + NBSP, NBSP + "»", "‹" + NBSP, NBSP + "›"],
  nb: ["«", "»", "‘", "’"],
  ja: ["「", "」", "『", "』"],
};

const APOSTROPHE = "’";

function marksFor(language) {
  return MARKS[(language || "en").split("-")[0].toLowerCase()] || MARKS.en;
}

// A quote opens at the start of a line, after a space, an opening bracket or a dash,
// or after another opening mark.
const OPENS_AFTER = /(^|[\s([{\u2014\u2013\-/«‹„‚“‘「『])$/u;

/** What a typed " or ' becomes, given the text before it in the paragraph. */
export function smartQuote(char, before, language) {
  const [od, cd, os, cs] = marksFor(language);
  // Still open in this paragraph (« oui ⎵"): a quote after a space closes it.
  const unclosed = (o, c) => before.lastIndexOf(o.trim()) > before.lastIndexOf(c.trim());
  // Japanese has no spaces between words: a quote closes the one still open.
  if (marksFor(language) === MARKS.ja) {
    if (char === '"') return unclosed(od, cd) ? cd : od;
    return unclosed(os, cs) ? cs : os;
  }
  const afterSpace = /\s$/u.test(before);
  if (char === '"') return OPENS_AFTER.test(before) && !(afterSpace && unclosed(od, cd)) ? od : cd;
  const opening = OPENS_AFTER.test(before) && !(afterSpace && unclosed(os, cs));
  if (opening) return os;
  // After a letter or digit: an apostrophe (don't, l’homme), unless a single quote
  // opened earlier in the paragraph is still open.
  const open = before.lastIndexOf(os.trim());
  const closed = before.lastIndexOf(cs.trim());
  if (/[\p{L}\p{N}]$/u.test(before) && !(open >= 0 && open > closed)) {
    return APOSTROPHE;
  }
  return cs;
}

const key = new PluginKey("sciribeQuotes");

/** The plugin; `language()` gives the paper's language code (null: plain quotes). */
export function quotesPlugin(language) {
  let busy = false;
  let last = null; // {from, to, straight}: the mark just typed, for Backspace
  return new Plugin({
    key,
    view: () => ({
      update(view, prev) {
        if (last && view.state.doc !== prev.doc && !view.state.doc.eq(prev.doc)) {
          const sel = view.state.selection;
          if (!sel.empty || sel.from !== last.to) last = null;
        }
      },
    }),
    props: {
      handleTextInput(view, from, to, text) {
        if (busy || (text !== '"' && text !== "'")) return false;
        const lang = language();
        if (!lang) return false;
        const $from = view.state.doc.resolve(from);
        if (!$from.parent.isTextblock || $from.parent.type.spec.code) return false;
        const before = $from.parent.textBetween(0, $from.parentOffset, "\n", "\ufffc");
        const mark = smartQuote(text, before, lang);
        // French " »" after a typed space: the space is the mark's own.
        if (mark.startsWith(NBSP) && /[ \u00a0]$/.test(before) && from === to) from -= 1;
        // The other typing handlers (labels, text after a deletion) see the mark.
        busy = true;
        let handled = false;
        try {
          handled = view.someProp("handleTextInput", (f) => f(view, from, to, mark)) || false;
        } finally {
          busy = false;
        }
        if (!handled) view.dispatch(view.state.tr.insertText(mark, from, to).scrollIntoView());
        const end = view.state.selection.from;
        last = { from: end - mark.length, to: end, straight: text, mark };
        return true;
      },
      handleKeyDown(view, event) {
        if (event.key !== "Backspace" || !last) return false;
        const sel = view.state.selection;
        const done = last;
        last = null;
        if (!sel.empty || sel.from !== done.to) return false;
        if (view.state.doc.textBetween(done.from, done.to) !== done.mark) return false;
        view.dispatch(view.state.tr.insertText(done.straight, done.from, done.to));
        return true;
      },
    },
  });
}
