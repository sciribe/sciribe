// Citations in the LaTeX view lead to their references (PLAN.md §3, step 4), as chips
// do in the Word view: hovering a \cite shows its papers, as the chip's tip does, and
// a click on a key in it shows that paper in the References tab (a click elsewhere on
// the command shows all of its papers). The click still puts the cursor there.

import { parseCite } from "./citations.js";

import { tx } from "./text.js";
const LATEX_CITE = /\\[A-Za-z]*cite[A-Za-z]*\*?\s*(?:\[[^\]\n]*\]\s*){0,2}\{[^}\n]*\}/g;

/**
 * The citation at `pos` in a line of text starting at `lineFrom`: { from, to, keys,
 * key } (key: the one under `pos`, or null on the command itself), or null.
 */
export function citeAt(line, lineFrom, pos) {
  for (const m of line.matchAll(LATEX_CITE)) {
    const from = lineFrom + m.index;
    const to = from + m[0].length;
    if (pos < from || pos > to) continue;
    const parsed = parseCite(m[0]);
    if (!parsed) return null;
    const open = from + m[0].lastIndexOf("{") + 1;
    let key = null;
    if (pos >= open && pos < to) {
      let at = open;
      for (const part of m[0].slice(open - from, -1).split(",")) {
        const end = at + part.length;
        if (pos >= at && pos <= end && part.trim()) key = part.trim();
        at = end + 1;
      }
    }
    return { from, to, keys: parsed.keys, key };
  }
  return null;
}

/** tip(keys): the papers' lines; onShow(keys): show them in the References tab. */
export function attachCiteLinks(view, CM, { tip, onShow }) {
  const at = (pos) => {
    const line = view.state.doc.lineAt(pos);
    return citeAt(line.text, line.from, pos);
  };
  const hover = CM.hoverTooltip((_view, pos) => {
    const found = at(pos);
    if (!found) return null;
    return {
      pos: found.from,
      end: found.to,
      above: true,
      create: () => {
        const dom = document.createElement("div");
        dom.className = "sc-cite-tip";
        dom.textContent = tx("editor.latex_cite_links.nclick_to_show_in_references", { value: tip(found.keys) });
        return { dom };
      },
    };
  });
  const click = CM.EditorView.domEventHandlers({
    click(event, v) {
      if (event.button !== 0 || event.shiftKey || event.metaKey || event.ctrlKey || event.altKey) return false;
      const pos = v.posAtCoords({ x: event.clientX, y: event.clientY });
      const found = pos === null ? null : at(pos);
      if (found) onShow(found.key ? [found.key] : found.keys);
      return false; // the cursor goes there as usual
    },
  });
  view.dispatch({ effects: CM.StateEffect.appendConfig.of([hover, click]) });
}

// The References section's BibTeX style is the paper's citation style, chosen in the
// template bar (PLAN.md §3; a paper's own .bst comes with Phase 7's LaTeX import): a
// \bibliographystyle typed there with another style is ignored when compiling, and
// shown struck through with a note saying so.
const STYLE_LINE = /\\bibliographystyle\s*\{([^{}\n]*)\}(?=\s*\\bibliography\s*\{references\})/g;
export const IGNORED_STYLE = tx("editor.latex_cite_links.ignored_the_citation_style_is");

/** The \bibliographystyle commands naming a style other than `bst`: [{from, to}]. */
export function ignoredStyles(text, bst) {
  if (!bst) return [];
  return [...text.matchAll(STYLE_LINE)]
    .filter((m) => m[1].trim() !== bst)
    .map((m) => ({ from: m.index, to: m.index + m[0].length }));
}

/** Marks them in the LaTeX view; returns a function to call when the style changes. */
export function attachStyleNote(view, CM, bst) {
  const refresh = CM.StateEffect.define();
  const build = (state) =>
    CM.Decoration.set(
      ignoredStyles(state.doc.toString(), bst()).map((r) =>
        CM.Decoration.mark({ class: "sc-ignored", attributes: { title: IGNORED_STYLE } }).range(r.from, r.to),
      ),
      true,
    );
  const field = CM.StateField.define({
    create: build,
    update: (marks, tr) => (tr.docChanged || tr.effects.some((e) => e.is(refresh)) ? build(tr.state) : marks),
    provide: (f) => CM.EditorView.decorations.from(f),
  });
  view.dispatch({ effects: CM.StateEffect.appendConfig.of([field]) });
  return () => view.dispatch({ effects: refresh.of(null) });
}
