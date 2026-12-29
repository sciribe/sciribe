import { tx } from "./text.js";
// The preamble in the LaTeX view folds away (PLAN.md §2.3): every line before
// \begin{document} becomes one line, "Preamble · 42 lines", folded each time the
// LaTeX view opens. Clicking it, or the fold arrow in the gutter, shows the lines;
// the arrow folds them again. CM is NiceGUI's CodeMirror module.

const BEGIN = "\\begin{document}";

// The preamble's range: from the start to the end of the line before \begin{document}.
export function preambleRange(doc) {
  const text = doc.toString();
  const begin = text.indexOf(BEGIN);
  if (begin < 0) return null;
  const line = doc.lineAt(begin);
  if (line.number < 2) return null;
  const last = doc.line(line.number - 1);
  return last.to > 0 ? { from: 0, to: last.to, lines: line.number - 1 } : null;
}

export function attachPreambleFold(view, CM) {
  const extensions = [
    // The gutter's fold arrow on the first line folds the whole preamble.
    CM.foldService.of((state, lineStart) => {
      if (lineStart !== 0) return null;
      const range = preambleRange(state.doc);
      return range ? { from: range.from, to: range.to } : null;
    }),
    CM.codeFolding({
      placeholderDOM(editorView, onclick, prepared) {
        const span = document.createElement("span");
        span.className = prepared ? "sc-cm-preamble" : "cm-foldPlaceholder";
        span.textContent = prepared || "…";
        span.title = prepared ? tx("editor.latex_fold.show_the_preamble") : tx("editor.latex_fold.unfold");
        span.addEventListener("click", onclick);
        return span;
      },
      preparePlaceholder(state, range) {
        if (range.from !== 0) return null;
        const lines = state.doc.lineAt(range.to).number;
        return `▸ Preamble · ${lines} lines (\\documentclass, packages, settings)`;
      },
    }),
  ];
  view.dispatch({ effects: CM.StateEffect.appendConfig.of(extensions) });

  return {
    // Fold the preamble (when the LaTeX view opens).
    fold() {
      const range = preambleRange(view.state.doc);
      if (!range) return;
      let folded = false;
      CM.foldedRanges(view.state).between(0, 1, (from) => {
        if (from === 0) folded = true;
      });
      if (!folded) view.dispatch({ effects: CM.foldEffect.of({ from: range.from, to: range.to }) });
    },
  };
}

// Unfold whatever hides from..to (Find shows a match in the preamble).
export function unfoldAround(view, CM, from, to) {
  const effects = [];
  CM.foldedRanges(view.state).between(from, to, (a, b) => {
    effects.push(CM.unfoldEffect.of({ from: a, to: b }));
  });
  if (effects.length) view.dispatch({ effects });
}
