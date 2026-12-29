import { createAnswerView } from "sciribe-components";

// One AI answer's text in the side panel (PLAN.md §2.4): Markdown and typeset maths.
export default {
  template: `<div></div>`,
  props: { text: String },
  mounted() {
    this.view = createAnswerView(this.$el);
    this.view.setText(this.text || "");
  },
  watch: {
    text(value) { this.view.setText(value || ""); },
  },
  methods: {
    setText(value) { this.view.setText(value || ""); },
  },
};
