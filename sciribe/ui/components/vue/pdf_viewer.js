import { PdfView } from "sciribe-components";

export default {
  // The pages, and under them the zoom strip (decided 2026-12-28): never over a page.
  template: `<div style="height:100%;display:flex;flex-direction:column">
    <div ref="scroller" class="sc-pdf-scroller" style="flex:1;min-height:0;overflow:auto;background:#e6e6ea"></div>
    <div ref="bar" class="sc-pdf-zoom"></div>
  </div>`,
  props: { url: String, changes: Object, limit: Number },
  mounted() {
    this.view = new PdfView(this.$refs.scroller, this.$refs.bar);
    this.view.setChanges(this.changes);
    this.view.setLimit(this.limit);
    this.view.onChangeClick = (id) => this.$emit("change_click", { id });
    this.view.onSyncClick = (page, x, y) => this.$emit("sync_click", { page, x, y });
    if (this.url) this.load(this.url);
  },
  watch: {
    url(value) {
      if (value) this.load(value);
      else this.view.clear();
    },
    changes(value) {
      this.view.setChanges(value);
    },
    limit(value) {
      this.view.setLimit(value);
    },
  },
  methods: {
    async load(url) {
      try {
        const pages = await this.view.load(url);
        if (pages) this.$emit("rendered", { url, pages });
      } catch (err) {
        this.$emit("render_error", String(err));
      }
    },
    showSpot(page, top, bottom, left, right) {
      return this.view.showSpot(page, top, bottom, left, right);
    },
    reload() {
      if (this.url) this.load(this.url);
    },
  },
};
