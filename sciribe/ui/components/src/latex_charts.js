import { tx } from "./text.js";
// Charts in the LaTeX view (PLAN.md §12, Phase 5 step 6b-2): an "Edit chart" button at
// the end of a chart's \includegraphics line opens the chart dialog, as the button on
// the figure's bar does in the Word view. Update writes the new file into the line;
// with Track changes on the figure is replaced as one change (the old one pending
// deletion, the new one inserted), as in the Word view.
//
// CM is NiceGUI's CodeMirror module (the same copy as the editor's).

const CHART = /\\includegraphics(?:\[[^\]]*\])?\{assets\/([A-Za-z0-9_-]+\/chart\.pdf)\}/g;

// The figure environment around `pos`: { from, to } over \begin{figure…} … \end{figure…}.
function figureAround(text, pos) {
  const begin = text.lastIndexOf("\\begin{figure", pos);
  if (begin < 0) return null;
  const end = text.indexOf("\\end{figure", pos);
  if (end < 0) return null;
  const close = text.indexOf("}", end);
  // Another figure must not start between them.
  if (text.slice(begin + 1, pos).includes("\\end{figure")) return null;
  return { from: begin, to: close + 1 };
}

/** The chart `ref` in the LaTeX text replaced by `next` (Update in the chart dialog);
 *  `near`: where its line was, if the same chart is shown twice. */
export function replaceLatexChart(view, ref, next, near = 0) {
  const text = view.state.doc.toString();
  const needle = `assets/${ref}`;
  let at = -1;
  for (let i = text.indexOf(needle); i >= 0; i = text.indexOf(needle, i + 1)) {
    if (at < 0 || Math.abs(i - near) < Math.abs(at - near)) at = i;
  }
  if (at < 0 || ref === next) return;
  const env = figureAround(text, at);
  if (env && view.sciribeChanges?.isTracking?.()) {
    // Track changes on: the new figure written after the old one, then the old one
    // removed, each as typed, so each change is exactly its figure (the blank line
    // between them not part of either): an inserted figure and a deleted one, read
    // back as such in the Word view.
    const body = text.slice(env.from, env.to);
    const offset = at - env.from;
    const insert = body.slice(0, offset) + `assets/${next}` + body.slice(offset + needle.length);
    view.dispatch({ changes: { from: env.to, insert: "\n\n" } });
    view.dispatch({ changes: { from: env.to + 2, insert }, userEvent: "input", scrollIntoView: true });
    view.dispatch({ changes: { from: env.from, to: env.to }, userEvent: "delete" });
  } else {
    view.dispatch({ changes: { from: at + 7, to: at + needle.length, insert: next }, userEvent: "input" });
  }
  view.focus();
}

export function attachLatexCharts(view, CM, { edit }) {
  class EditWidget extends CM.WidgetType {
    constructor(ref, at) {
      super();
      this.ref = ref;
      this.at = at;
    }
    eq(other) {
      return other.ref === this.ref && other.at === this.at;
    }
    toDOM(editorView) {
      const span = document.createElement("span");
      span.className = "sc-cm-authors sc-cm-chart";
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = tx("editor.latex_charts.edit_chart");
      b.title = tx("editor.latex_charts.edit_the_chart_s_data");
      b.addEventListener("mousedown", (e) => e.preventDefault());
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        edit(this.ref, (next) => replaceLatexChart(editorView, this.ref, next, this.at));
      });
      span.append(b);
      return span;
    }
    ignoreEvent() {
      return true;
    }
  }

  function decorations(state) {
    const text = state.doc.toString();
    const ranges = [];
    for (const m of text.matchAll(CHART)) {
      const line = state.doc.lineAt(m.index);
      ranges.push(CM.Decoration.widget({ widget: new EditWidget(m[1], m.index), side: 1 }).range(line.to));
    }
    return CM.Decoration.set(ranges, true);
  }

  const field = CM.StateField.define({
    create: (state) => decorations(state),
    update: (value, tr) => (tr.docChanged ? decorations(tr.state) : value),
    provide: (f) => CM.EditorView.decorations.from(f),
  });
  view.dispatch({ effects: CM.StateEffect.appendConfig.of([field]) });
}
