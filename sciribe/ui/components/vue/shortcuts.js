import { createWindowShortcuts, recordKeys } from "sciribe-components";

// The window's shortcuts (PLAN.md §2.5), and recording new keys for Settings.
export default {
  template: `<span style="display:none"></span>`,
  props: { bindings: Object },
  mounted() {
    this.api = createWindowShortcuts(this.bindings, (action) => this.$emit("action", { action }));
  },
  beforeUnmount() {
    this.api?.destroy();
    this.stopRecording?.();
  },
  watch: {
    bindings(value) {
      this.api.setBindings(value);
    },
  },
  methods: {
    record() {
      this.stopRecording?.();
      this.stopRecording = recordKeys((keys) => {
        this.stopRecording = null;
        this.$emit("recorded", { keys });
      });
    },
    stop() {
      this.stopRecording?.();
      this.stopRecording = null;
    },
  },
};
