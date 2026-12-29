import { createFindBar } from "sciribe-components";
import * as CM from "nicegui-codemirror";

// Find and replace (PLAN.md §2.5.2) for the Word view (`word`: the WordEditor's
// element id) and the LaTeX view (`latex`: the ui.codemirror's element id).
export default {
  template: `<div class="sc-find-host"></div>`,
  props: { word: Number, latex: Number },
  mounted() {
    const latexView = () => getElement(this.latex)?.editor;
    this.api = createFindBar(this.$el, {
      word: () => getElement(this.word)?.api?.editor,
      latex: latexView,
      latexShown: () => latexView()?.dom.offsetParent != null,
      CM,
    });
  },
  beforeUnmount() {
    this.api?.destroy();
  },
  methods: {
    open(withReplace) { this.api.open(withReplace); },
    next() { this.api.next(); },
    previous() { this.api.previous(); },
    close() { this.api.close(); },
    viewChanged() { this.api.viewChanged(); },
  },
};
