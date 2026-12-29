// PDF preview with pdf.js (PLAN.md §2.3). A new PDF is rendered off-screen and
// swapped in only when ready, at the same relative scroll position, so the old
// preview stays visible while the new one is drawn.
//
// Pending changes: the preview's LaTeX puts an invisible link around each inserted
// run and a dot where text was deleted (sciribe/core/latex/writer.py, MARK_URL).
// Their rectangles become a green background, a change bar in the margin and a
// deletion marker; hovering names the author, a click reports the change.

// The legacy build carries polyfills for JavaScript features that the macOS
// system WebKit (used by the desktop window) lacks, e.g. Map.getOrInsertComputed.
import * as pdfjs from "pdfjs-dist/legacy/build/pdf.mjs";
import { injectStyles } from "./styles.js";

import { tx } from "./text.js";
// Built from a variable so Vite leaves it alone; the worker sits next to index.js.
const MARK_URL = "https://sciribe.invalid/";

const workerFile = "pdf.worker.min.mjs";
pdfjs.GlobalWorkerOptions.workerSrc = new URL(workerFile, import.meta.url).href;

// A PDF figure's first page as a PNG (Phase 5 step 1c), for the Word view to show
// as an image; drawn about `width` pixels wide.
export async function pdfFirstPage(url, width = 1400) {
  const task = pdfjs.getDocument({ url });
  try {
    const doc = await task.promise;
    const page = await doc.getPage(1);
    const base = page.getViewport({ scale: 1 });
    const viewport = page.getViewport({ scale: Math.min(4, width / base.width) });
    const canvas = document.createElement("canvas");
    canvas.width = Math.floor(viewport.width);
    canvas.height = Math.floor(viewport.height);
    const context = canvas.getContext("2d");
    context.fillStyle = "#fff"; // a PDF page is paper: white behind what it draws
    context.fillRect(0, 0, canvas.width, canvas.height);
    await page.render({ canvas, canvasContext: context, viewport }).promise;
    return await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
  } finally {
    task.destroy();
  }
}

// Zoom (decided 2026-12-28): fit the panel's width (the default, following the panel as
// it is resized), the whole page in its height, or a size of its own (100% = the paper's
// real size). Kept for next time.
const ZOOM_KEY = "sciribe.previewZoom";
const STEPS = [50, 67, 75, 90, 100, 110, 125, 150, 175, 200];
const REAL = 96 / 72; // CSS pixels per PDF point at 100%
const REDRAW_AFTER = 250; // ms after the panel stops changing size

function savedZoom() {
  try {
    const z = JSON.parse(localStorage.getItem(ZOOM_KEY) || "null");
    if (z && ["width", "page", "fixed"].includes(z.mode)) return { mode: z.mode, percent: Number(z.percent) || 100 };
  } catch {
    // a damaged value: the default
  }
  return { mode: "width", percent: 100 };
}

export class PdfView {
  constructor(scroller, bar = null) {
    injectStyles();
    this.scroller = scroller;
    this.bar = bar;
    this.zoom = savedZoom();
    this.doc = null; // the PDF shown, kept to draw again at another size
    this.task = null;
    this.drawnWidth = 0;
    this.buildBar();
    this.resizeTimer = null;
    this.resizes = new ResizeObserver(() => {
      if (!this.doc || this.zoom.mode === "fixed") return;
      if (Math.abs(this.scroller.clientWidth - this.drawnWidth) < 4 && this.zoom.mode === "width") return;
      clearTimeout(this.resizeTimer);
      this.resizeTimer = setTimeout(() => this.redraw(), REDRAW_AFTER);
    });
    this.resizes.observe(scroller);
    // Pinch on a trackpad, or Cmd/Ctrl + scroll: zoom.
    scroller.addEventListener(
      "wheel",
      (event) => {
        if (!(event.ctrlKey || event.metaKey) || !this.doc) return;
        event.preventDefault();
        const now = this.percentShown();
        const next = Math.round(Math.min(200, Math.max(50, now * (event.deltaY < 0 ? 1.08 : 1 / 1.08))));
        this.setZoom({ mode: "fixed", percent: next }, REDRAW_AFTER);
      },
      { passive: false },
    );
    this.current = null;
    this.generation = 0;
    this.authors = {}; // change id -> author, for the tooltips
    this.onChangeClick = null;
    this.limit = null; // the template's page limit (step 7f)
    // Cmd/Ctrl+click on a page: (page, x, y) in PDF points from its top left
    // (Phase 9 step 9e), for the text to show that place.
    this.onSyncClick = null;
    scroller.addEventListener("click", (event) => {
      if (!(event.metaKey || event.ctrlKey) || !this.onSyncClick) return;
      const box = event.target.closest?.(".sc-pdf-page");
      const canvas = box?.querySelector("canvas");
      if (!box || !canvas || !this.current?.contains(box)) return;
      event.preventDefault();
      const rect = canvas.getBoundingClientRect();
      const page = [...this.current.children].indexOf(box) + 1;
      const width = Number(box.dataset.width);
      const x = ((event.clientX - rect.left) / rect.width) * width;
      const y = ((event.clientY - rect.top) / rect.height) * Number(box.dataset.height);
      this.onSyncClick(page, x, y);
    });
  }

  // A place in the PDF, in PDF points: scrolled to and flashed (step 9e).
  showSpot(page, top, bottom, left, right) {
    const box = this.current?.children[page - 1];
    const canvas = box?.querySelector("canvas");
    if (!box || !canvas) return false;
    const scale = canvas.clientWidth / Number(box.dataset.width);
    const flash = document.createElement("div");
    flash.className = "sc-pdf-flash";
    const pad = 3;
    Object.assign(flash.style, {
      left: `${left * scale - pad}px`,
      top: `${top * scale - pad}px`,
      width: `${(right - left) * scale + 2 * pad}px`,
      height: `${(bottom - top) * scale + 2 * pad}px`,
    });
    box.querySelectorAll(":scope > .sc-pdf-flash").forEach((old) => old.remove());
    box.appendChild(flash);
    setTimeout(() => flash.remove(), 1700);
    const s = this.scroller;
    const boxTop = box.getBoundingClientRect().top - s.getBoundingClientRect().top + s.scrollTop;
    s.scrollTo({ top: Math.max(0, boxTop + top * scale - s.clientHeight / 3), behavior: "smooth" });
    return true;
  }

  // The page limit: the last allowed page bordered yellow, the pages over it red, each
  // with a small tag saying so (Phase 7 step 7f).
  setLimit(limit) {
    this.limit = Number.isInteger(limit) && limit > 0 ? limit : null;
    if (this.current) this.markLimit(this.current);
  }

  markLimit(pages) {
    const boxes = [...pages.querySelectorAll(":scope > .sc-pdf-page")];
    boxes.forEach((box, i) => {
      const n = i + 1;
      box.classList.remove("sc-pdf-last", "sc-pdf-over");
      box.querySelector(":scope > .sc-pdf-limit")?.remove();
      const limit = this.limit;
      if (!limit || n < limit || boxes.length < limit) return;
      const over = n > limit;
      box.classList.add(over ? "sc-pdf-over" : "sc-pdf-last");
      const tag = document.createElement("div");
      tag.className = "sc-pdf-limit";
      tag.textContent = over ? tx("editor.pdf_view.over_the_limit_of_pages", { limit }) : tx("editor.pdf_view.last_page_allowed", { limit });
      box.title = over
        ? tx("editor.pdf_view.the_template_allows_pages_this", { limit })
        : tx("editor.pdf_view.the_template_allows_pages_this_2", { limit });
      box.appendChild(tag);
    });
  }

  // The authors of the pending changes; the tooltips of the drawn marks follow.
  setChanges(authors) {
    this.authors = authors || {};
    for (const mark of this.current?.querySelectorAll("[data-change]") || []) {
      mark.title = this.tooltip(mark.dataset.kind, mark.dataset.change);
    }
  }

  tooltip(kind, id) {
    const author = this.authors[id] || "AI";
    return tx(kind === "d" ? "editor.tracked_changes.pending_deletion" : "editor.tracked_changes.pending_acceptance", { author });
  }

  async drawMarks(page, viewport, ratio, box) {
    const annotations = await page.getAnnotations({ intent: "display" });
    const width = viewport.width / ratio;
    for (const annotation of annotations) {
      const url = annotation.url || "";
      if (annotation.subtype !== "Link" || !url.startsWith(MARK_URL)) continue;
      const [kind, id] = url.slice(MARK_URL.length).split("/");
      if (!id || (kind !== "i" && kind !== "d")) continue;
      // The PDF rectangle in page pixels, through the viewport's transform.
      const [a, b, c, d, e, f] = viewport.transform;
      const [rx1, ry1, rx2, ry2] = annotation.rect;
      const point = (x, y) => [(a * x + c * y + e) / ratio, (b * x + d * y + f) / ratio];
      const [x1, y1] = point(rx1, ry1);
      const [x2, y2] = point(rx2, ry2);
      const left = Math.min(x1, x2);
      const top = Math.min(y1, y2);
      const w = Math.abs(x2 - x1);
      const h = Math.abs(y2 - y1);
      const mark = document.createElement("div");
      mark.className = kind === "d" ? "sc-pdf-del" : "sc-pdf-ins";
      mark.dataset.change = id;
      mark.dataset.kind = kind;
      mark.title = this.tooltip(kind, id);
      Object.assign(mark.style, kind === "d"
        ? { left: `${left - 1}px`, top: `${top}px`, height: `${h}px` }
        : { left: `${left}px`, top: `${top}px`, width: `${w}px`, height: `${h}px` });
      mark.addEventListener("click", () => this.onChangeClick?.(id));
      box.appendChild(mark);
      // The change bar sits in the margin of the column the change is in.
      const bar = document.createElement("div");
      bar.className = "sc-pdf-bar";
      bar.style.top = `${top}px`;
      bar.style.height = `${h}px`;
      bar.style[left + w / 2 < width / 2 ? "left" : "right"] = "6px";
      box.appendChild(bar);
    }
  }

  // The zoom strip under the pages: − 100% + | Fit width | Whole page.
  buildBar() {
    if (!this.bar) return;
    const button = (label, title, onPress) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = label;
      b.title = title;
      b.addEventListener("click", onPress);
      this.bar.append(b);
      return b;
    };
    const step = (up) => {
      const now = this.percentShown();
      const next = up ? STEPS.find((p) => p > now + 0.5) ?? 200 : [...STEPS].reverse().find((p) => p < now - 0.5) ?? 50;
      this.setZoom({ mode: "fixed", percent: next });
    };
    this.outButton = button("−", tx("editor.pdf_view.zoom_out"), () => step(false));
    this.percentButton = button("100%", tx("editor.pdf_view.real_size_100"), () => this.setZoom({ mode: "fixed", percent: 100 }));
    this.percentButton.className = "sc-zoom-percent";
    this.inButton = button("+", tx("editor.pdf_view.zoom_in"), () => step(true));
    const line = document.createElement("span");
    line.className = "sc-zoom-line";
    this.bar.append(line);
    this.widthButton = button(tx("editor.pdf_view.fit_width"), tx("editor.pdf_view.pages_as_wide_as_the"), () => this.setZoom({ mode: "width" }));
    this.pageButton = button(tx("editor.pdf_view.whole_page"), tx("editor.pdf_view.a_whole_page_in_the"), () => this.setZoom({ mode: "page" }));
    this.showBar();
  }

  showBar() {
    if (!this.bar) return;
    this.bar.style.display = this.doc ? "" : "none";
    this.widthButton.classList.toggle("on", this.zoom.mode === "width");
    this.pageButton.classList.toggle("on", this.zoom.mode === "page");
    this.percentButton.textContent = `${Math.round(this.percentShown())}%`;
  }

  setZoom(zoom, delay = 0) {
    this.zoom = { mode: zoom.mode, percent: zoom.percent ?? this.zoom.percent };
    try {
      localStorage.setItem(ZOOM_KEY, JSON.stringify(this.zoom));
    } catch {
      // not kept: still used now
    }
    this.showBar();
    clearTimeout(this.resizeTimer);
    if (delay) this.resizeTimer = setTimeout(() => this.redraw(), delay);
    else this.redraw();
  }

  // CSS pixels per PDF point for a page of `base` size.
  scaleFor(base) {
    const width = Math.max(120, this.scroller.clientWidth - 32);
    const height = Math.max(120, this.scroller.clientHeight - 32);
    if (this.zoom.mode === "width") return width / base.width;
    if (this.zoom.mode === "page") return Math.min(width / base.width, height / base.height);
    return (this.zoom.percent / 100) * REAL;
  }

  // The size shown, in percent of the paper's real size.
  percentShown() {
    if (this.zoom.mode === "fixed" || !this.pageSize) return this.zoom.percent;
    return (this.scaleFor(this.pageSize) / REAL) * 100;
  }

  clear() {
    this.generation++;
    this.current?.remove();
    this.current = null;
    this.task?.destroy();
    this.task = null;
    this.doc = null;
    this.showBar();
  }

  async load(url) {
    const generation = ++this.generation;
    // pdf.js 6: a document is released through its loading task.
    const task = pdfjs.getDocument({ url });
    const doc = await task.promise;
    if (generation !== this.generation || !(await this.draw(doc, generation))) {
      task.destroy();
      return false;
    }
    if (this.task && this.task !== task) this.task.destroy();
    this.task = task;
    this.doc = doc;
    this.showBar();
    return doc.numPages;
  }

  // The PDF shown drawn again at the zoom's size (the panel resized, the zoom changed).
  async redraw() {
    if (!this.doc) return;
    const generation = ++this.generation;
    try {
      await this.draw(this.doc, generation);
    } catch (err) {
      if (generation === this.generation) console.error("The preview could not be drawn again", err);
    }
    this.showBar();
  }

  async draw(doc, generation) {
    const pages = document.createElement("div");
    pages.className = "sc-pdf-pages";
    this.drawnWidth = this.scroller.clientWidth;
    const ratio = window.devicePixelRatio || 1;
    for (let n = 1; n <= doc.numPages; n++) {
      const page = await doc.getPage(n);
      const base = page.getViewport({ scale: 1 });
      if (n === 1) this.pageSize = { width: base.width, height: base.height };
      const viewport = page.getViewport({ scale: this.scaleFor(base) * ratio });
      const canvas = document.createElement("canvas");
      canvas.width = Math.floor(viewport.width);
      canvas.height = Math.floor(viewport.height);
      canvas.style.width = `${Math.floor(viewport.width / ratio)}px`;
      canvas.style.height = `${Math.floor(viewport.height / ratio)}px`;
      await page.render({ canvas, viewport }).promise;
      const box = document.createElement("div");
      box.className = "sc-pdf-page";
      box.dataset.width = String(base.width);
      box.dataset.height = String(base.height);
      box.appendChild(canvas);
      try {
        await this.drawMarks(page, viewport, ratio, box);
      } catch (err) {
        console.error("Pending changes could not be marked in the preview", err);
      }
      pages.appendChild(box);
      if (generation !== this.generation) return false;
    }
    this.markLimit(pages);
    const s = this.scroller;
    const fraction = s.scrollHeight > s.clientHeight ? s.scrollTop / (s.scrollHeight - s.clientHeight) : 0;
    if (this.current) this.current.replaceWith(pages);
    else s.appendChild(pages);
    this.current = pages;
    s.scrollTop = fraction * Math.max(0, s.scrollHeight - s.clientHeight);
    return true;
  }
}
