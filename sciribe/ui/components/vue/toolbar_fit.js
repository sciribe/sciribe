import { fitToolbar, toolbarTips } from "sciribe-components";

// Placed inside the toolbar; keeps it on one row (see src/toolbar_fit.js) and gives
// its buttons Fluent tooltips (see src/tooltips.js).
export default {
  template: `<span style="display:none"></span>`,
  mounted() {
    this.api = fitToolbar(this.$el.parentElement);
    this.tips = toolbarTips(this.$el.parentElement);
  },
  beforeUnmount() {
    this.api?.destroy();
    this.tips?.destroy();
  },
};
