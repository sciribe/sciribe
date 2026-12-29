// Images in the Word view (PLAN.md §12, Phase 5 step 1): a figure is the image, a bar
// to size it, and its caption typed under it. The file is kept in the paper by Python
// (POST /asset/<window>), shown from GET /asset/<window>/<id>/<name>.

import { Node } from "@tiptap/core";
import { NodeSelection, Plugin, PluginKey, TextSelection } from "@tiptap/pm/state";
import { showToast } from "./fields.js";
import { pdfFirstPage } from "./pdf_view.js";
import { newId, NO_TRACK, trackInserted } from "./track_edits.js";
import { clipboardTables } from "./tables.js";
import { renameFigureKey } from "./xref.js";

import { tx } from "./text.js";
export const IMAGE_WIDTHS = [100, 75, 50];
const FIELDS = ["title", "authors", "abstract", "keywords"];

// A chart's saved data and settings (step 6b-1), or null for an image; asked once per
// file (a file never changes under its id). Charts are kept as <id>/chart.pdf.
const charts = new Map();
export function chartOf(asset) {
  if (!asset?.endsWith("/chart.pdf")) return Promise.resolve(null);
  if (!charts.has(asset)) {
    charts.set(
      asset,
      fetch(`/chart/${windowId()}/${asset.split("/")[0]}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((json) => json?.chart || null)
        .catch(() => null),
    );
  }
  return charts.get(asset);
}

// The window's id, from its address (/w/<id>).
export function windowId() {
  return location.pathname.match(/\/w\/([^/]+)/)?.[1] || "";
}

export function assetUrl(asset) {
  return `/asset/${windowId()}/${asset}`;
}

// What an <img> shows for an asset: the file, or for a PDF its first page drawn
// (step 1c), drawn once per asset; null when the PDF can't be drawn.
const drawn = new Map(); // asset -> Promise of an object URL or null
export function imageSource(asset) {
  if (!asset.toLowerCase().endsWith(".pdf")) return Promise.resolve(assetUrl(asset));
  if (!drawn.has(asset)) {
    drawn.set(
      asset,
      pdfFirstPage(assetUrl(asset))
        .then((blob) => (blob ? URL.createObjectURL(blob) : null))
        .catch(() => null),
    );
  }
  return drawn.get(asset);
}

// The file kept in the paper; its "<id>/<name>", or null with the reason shown.
export async function uploadImage(file) {
  try {
    const name = encodeURIComponent(file.name || "image.png");
    const reply = await fetch(`/asset/${windowId()}?name=${name}`, { method: "POST", body: file });
    const data = await reply.json();
    if (data.asset) {
      if (data.note) showToast(data.note);
      return data.asset;
    }
    showToast(data.error || tx("editor.figure.the_image_could_not_be"));
  } catch {
    showToast(tx("editor.figure.the_image_could_not_be"));
  }
  return null;
}

// fig: and the caption's first words, as Python's figure_key (images.py); `prefix`
// "sec" for a heading (step 2a).
export function figureKey(caption, taken, prefix = "fig") {
  const plain = caption.toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
  const words = plain.match(/[a-z0-9]+/g) || [];
  const stem = `${prefix}:` + (words.slice(0, 4).join("-") || ({ fig: "figure", tab: "table" }[prefix] || "section"));
  let key = stem;
  for (let n = 2; taken.has(key); n++) key = `${stem}-${n}`;
  return key;
}

function figureAt($pos) {
  for (let d = $pos.depth; d > 0; d--) {
    if ($pos.node(d).type.name === "figure") return { node: $pos.node(d), pos: $pos.before(d) };
  }
  return null;
}

// Where a figure goes for a position: between top-level blocks, after the opening
// fields and before the References section.
// A key field: clicking into it selects its whole value, so typing replaces it.
export function selectOnFocus(input) {
  let fresh = false;
  input.addEventListener("focus", () => {
    input.select();
    fresh = true;
  });
  // The click's mouseup would put the caret back where it landed.
  input.addEventListener("mouseup", (event) => {
    if (fresh) event.preventDefault();
    fresh = false;
  });
}

export function blockPlace(doc, pos) {
  const $pos = doc.resolve(Math.max(0, Math.min(pos, doc.content.size)));
  let at = $pos.depth >= 1 ? ($pos.parentOffset === 0 && $pos.depth === 1 ? $pos.before(1) : $pos.after(1)) : pos;
  let first = 0; // the first place after the fields
  let refs = doc.content.size;
  doc.forEach((node, offset) => {
    if (FIELDS.includes(node.type.name)) first = offset + node.nodeSize;
    if (node.type.name === "references") refs = Math.min(refs, offset);
  });
  return Math.min(Math.max(at, first), refs);
}

// Insert a figure for each asset at `pos` (or the cursor), the cursor in the first
// one's caption; with Track changes on, a pending insertion (step 3d).
export function insertFigures(editor, assets, pos = null, attrs = {}) {
  const { state } = editor;
  const { $from, empty } = state.selection;
  let at;
  const top = $from.depth >= 1 ? $from.node(1) : null;
  if (pos == null && empty && top?.type.name === "paragraph" && !top.content.size) {
    at = $from.before(1); // an empty paragraph: the figure goes in its place
  } else {
    at = blockPlace(state.doc, pos ?? $from.pos);
  }
  const nodes = assets.map((asset) => state.schema.nodes.figure.create({ asset, ...attrs }));
  const tr = state.tr;
  if (pos == null && empty && top?.type.name === "paragraph" && !top.content.size) {
    tr.replaceWith(at, at + top.nodeSize, nodes);
  } else {
    tr.insert(at, nodes);
  }
  tr.setSelection(TextSelection.create(tr.doc, at + 1)).setMeta(NO_TRACK, true).scrollIntoView();
  editor.view.dispatch(trackInserted(editor, tr));
  editor.view.focus();
}

// A chart edited (step 6b-1): the figure shows the new drawing, keeping its caption,
// key and place. With Track changes on, one change: the old figure pending deletion,
// the new one inserted after it (a figure that is itself new just changes).
export function replaceChart(editor, id, asset, wide = false) {
  let pos = null;
  editor.state.doc.forEach((n, offset) => {
    if (n.type.name === "figure" && n.attrs.id === id) pos = offset;
  });
  if (pos === null) return;
  const node = editor.state.doc.nodeAt(pos);
  if (node.attrs.asset === asset && (!wide || node.attrs.wide)) return;
  const tr = editor.state.tr.setMeta(NO_TRACK, true);
  const storage = editor.storage.trackEdits;
  let at = pos;
  if (storage?.on && storage.author && !node.attrs.change) {
    const change = { id: newId(), author: storage.author };
    tr.setNodeMarkup(pos, null, { ...node.attrs, change: { kind: "deletion", ...change } });
    at = pos + node.nodeSize;
    tr.insert(at, node.type.create({ ...node.attrs, id: undefined, asset, wide: node.attrs.wide || wide, change: { kind: "insertion", ...change } }, node.content));
  } else {
    tr.setNodeMarkup(pos, null, { ...node.attrs, asset, wide: node.attrs.wide || wide });
  }
  tr.setSelection(NodeSelection.create(tr.doc, at)).scrollIntoView();
  editor.view.dispatch(tr);
  editor.view.focus();
}

async function insertFiles(editor, files, pos) {
  const images = [...files];
  if (!images.length) return;
  const assets = [];
  for (const file of images) {
    const asset = await uploadImage(file);
    if (asset) assets.push(asset);
  }
  if (assets.length) insertFigures(editor, assets, pos);
}

function button(text, title, onClick) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = text;
  b.title = title;
  b.addEventListener("mousedown", (e) => {
    e.preventDefault();
    e.stopPropagation(); // not the image's click, which selects the figure
  });
  b.addEventListener("click", (e) => {
    e.preventDefault();
    onClick();
  });
  return b;
}

export const Figure = Node.create({
  name: "figure",
  group: "block",
  content: "inline*",
  defining: true,
  isolating: true,
  selectable: true,
  draggable: false,
  addAttributes: () => ({
    asset: { default: "", parseHTML: (el) => el.getAttribute("data-asset") || "", renderHTML: (a) => ({ "data-asset": a.asset }) },
    width: {
      default: 100,
      parseHTML: (el) => Number(el.getAttribute("data-width")) || 100,
      renderHTML: (a) => ({ "data-width": a.width }),
    },
    wide: { default: false, parseHTML: (el) => el.hasAttribute("data-wide"), renderHTML: (a) => (a.wide ? { "data-wide": "" } : {}) },
    key: { default: "", parseHTML: (el) => el.getAttribute("data-key") || "", renderHTML: (a) => (a.key ? { "data-key": a.key } : {}) },
    // A placement typed in the LaTeX view ("htbp"), kept as written (step 3b).
    placement: { default: "", parseHTML: (el) => el.getAttribute("data-placement") || "", renderHTML: (a) => (a.placement ? { "data-placement": a.placement } : {}) },
    // Pending as a whole with Track changes on (step 3d): { kind, id, author }; a copy
    // pasted elsewhere is new, so it isn't copied.
    change: { default: null, rendered: false, keepOnSplit: false },
  }),
  parseHTML: () => [{ tag: "figure[data-asset]", contentElement: "figcaption" }],
  renderHTML: ({ HTMLAttributes }) => ["figure", HTMLAttributes, ["figcaption", 0]],
  addKeyboardShortcuts() {
    return {
      // Enter in a caption: a new paragraph after the figure.
      Enter: ({ editor }) => {
        const found = figureAt(editor.state.selection.$from);
        if (!found) return false;
        const after = found.pos + found.node.nodeSize;
        return editor.chain().insertContentAt(after, { type: "paragraph" }).setTextSelection(after + 1).run();
      },
      // Backspace at the start of a caption selects the figure, rather than joining it.
      Backspace: ({ editor }) => {
        const { $from, empty } = editor.state.selection;
        const found = figureAt($from);
        if (!found || !empty || $from.parentOffset > 0) return false;
        editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, found.pos)));
        return true;
      },
    };
  },
  addNodeView:
    () =>
    ({ node, editor, getPos }) => {
      const dom = document.createElement("figure");
      dom.className = "sc-figure";
      const set = (attrs) => {
        const pos = getPos();
        if (typeof pos !== "number") return;
        const current = editor.state.doc.nodeAt(pos);
        editor.view.dispatch(editor.state.tr.setNodeMarkup(pos, undefined, { ...current.attrs, ...attrs }).setMeta(NO_TRACK, true));
      };
      const tools = document.createElement("div");
      tools.className = "sc-fig-tools";
      tools.contentEditable = "false";
      const sizes = IMAGE_WIDTHS.map((w) => {
        const b = button(`${w}%`, tx("editor.figure.width_of_the_column", { w }), () => set({ width: w }));
        b.className = "sc-fig-size";
        b.dataset.width = String(w);
        return b;
      });
      const span = button("", "", () => set({ wide: !current.attrs.wide }));
      span.className = "sc-fig-span";
      // The key cross-references use (step 2b): shown and edited here; a new one
      // renames every reference to the old.
      const keyBox = document.createElement("input");
      keyBox.className = "sc-fig-key";
      keyBox.spellcheck = false;
      keyBox.placeholder = "key";
      keyBox.title = tx("editor.figure.key_for_cross_references_renaming");
      keyBox.setAttribute("aria-label", tx("editor.figure.figure_key"));
      keyBox.addEventListener("mousedown", (e) => e.stopPropagation()); // not the image's click
      const fit = () => (keyBox.style.width = `${Math.max(6, Math.min(28, keyBox.value.length + 1))}ch`);
      const commit = () => {
        const pos = getPos();
        if (typeof pos !== "number") return;
        const why = renameFigureKey(editor, pos, keyBox.value);
        if (why) {
          showToast(why);
          keyBox.value = current.attrs.key || "";
          fit();
        }
      };
      selectOnFocus(keyBox);
      keyBox.addEventListener("input", fit);
      keyBox.addEventListener("keydown", (e) => {
        e.stopPropagation();
        if (e.key === "Enter") {
          e.preventDefault();
          commit();
          editor.commands.focus();
        } else if (e.key === "Escape") {
          e.preventDefault();
          keyBox.value = current.attrs.key || "";
          fit();
          editor.commands.focus();
        }
      });
      keyBox.addEventListener("blur", () => {
        if (keyBox.value.trim() !== (current.attrs.key || "")) commit();
      });
      // A chart is edited again in the chart dialog (step 6b-1): here, or a double-click.
      const editChart = () => {
        const pos = getPos();
        if (typeof pos === "number" && current.attrs.change?.kind !== "deletion") editor.sciribeEditChart?.(pos);
      };
      const chartButton = button(tx("editor.figure.edit_chart"), tx("editor.figure.edit_the_chart_s_data"), editChart);
      chartButton.className = "sc-fig-chart";
      chartButton.style.display = "none";
      tools.append(chartButton, ...sizes, keyBox);
      const box = document.createElement("div");
      box.className = "sc-fig-imgbox";
      box.contentEditable = "false";
      const img = document.createElement("img");
      img.alt = "";
      img.draggable = false;
      // A file the paper doesn't have (a path typed in the LaTeX view): said, not broken.
      const missing = document.createElement("div");
      missing.className = "sc-fig-missing";
      img.addEventListener("error", () => {
        missing.textContent = tx("editor.figure.image_not_found_in_the", { value: current.attrs.asset.split("/").pop() || "(none)" });
        box.classList.add("sc-fig-gone");
      });
      img.addEventListener("load", () => box.classList.remove("sc-fig-gone"));
      box.append(img, missing, tools, span);
      // A click on the image selects the figure (Delete removes it).
      box.addEventListener("mousedown", (e) => {
        e.preventDefault();
        const pos = getPos();
        if (typeof pos === "number") editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, pos)));
        editor.view.focus();
      });
      box.addEventListener("dblclick", (e) => {
        if (chartButton.style.display === "none" || tools.contains(e.target)) return;
        e.preventDefault();
        editChart();
      });
      const caption = document.createElement("figcaption");
      caption.className = "sc-fig-caption";
      dom.append(box, caption);
      let current = node;
      let shownAsset = null;
      const draw = (n) => {
        current = n;
        if (shownAsset !== n.attrs.asset) {
          shownAsset = n.attrs.asset;
          const wanted = shownAsset;
          imageSource(wanted).then((src) => {
            if (wanted !== shownAsset) return;
            if (src) img.setAttribute("src", src);
            else img.dispatchEvent(new Event("error"));
          });
          chartButton.style.display = "none";
          chartOf(wanted).then((chart) => {
            if (wanted === shownAsset) chartButton.style.display = chart ? "" : "none";
          });
        }
        chartButton.disabled = n.attrs.change?.kind === "deletion";
        dom.dataset.width = String(n.attrs.width);
        dom.toggleAttribute("data-wide", !!n.attrs.wide);
        box.style.width = `${n.attrs.width}%`;
        for (const b of sizes) b.classList.toggle("on", Number(b.dataset.width) === n.attrs.width);
        span.textContent = n.attrs.wide ? tx("editor.figure.spans_both_columns") : tx("editor.figure.single_column");
        span.title = n.attrs.wide ? tx("editor.figure.click_to_keep_it_in") : tx("editor.figure.click_to_span_both_columns");
        caption.classList.toggle("sc-fig-empty", n.content.size === 0);
        if (document.activeElement !== keyBox) {
          keyBox.value = n.attrs.key || "";
          fit();
        }
      };
      draw(node);
      return {
        dom,
        contentDOM: caption,
        update(next) {
          if (next.type.name !== "figure") return false;
          draw(next);
          return true;
        },
        stopEvent: (event) => box.contains(event.target),
        ignoreMutation: (m) => !caption.contains(m.target) || m.type === "attributes" && m.target === caption,
      };
    },
  addProseMirrorPlugins() {
    const editor = this.editor;
    return [
      new Plugin({
        key: new PluginKey("sciribeFigures"),
        props: {
          // Pasted image files are kept in the paper and inserted at the cursor.
          handlePaste(view, event) {
            const files = [...(event.clipboardData?.files || [])];
            if (!files.length || clipboardTables(event.clipboardData)) return false;
            event.preventDefault();
            insertFiles(editor, files, null);
            return true;
          },
          // Dropped files go between the blocks where they are dropped.
          handleDrop(view, event, _slice, moved) {
            if (moved) return false;
            const files = [...(event.dataTransfer?.files || [])];
            if (!files.length) return false;
            event.preventDefault();
            const at = view.posAtCoords({ left: event.clientX, top: event.clientY });
            insertFiles(editor, files, at ? at.pos : null);
            return true;
          },
        },
        // The key from the caption, when the cursor first leaves a captioned figure.
        appendTransaction(transactions, oldState, state) {
          if (!transactions.some((t) => t.selectionSet || t.docChanged)) return null;
          const was = oldState.selection.node;
          const left = figureAt(oldState.selection.$from) || (was?.type.name === "figure" ? { node: was } : null);
          if (!left) return null;
          const now = figureAt(state.selection.$from);
          if (now && now.node.attrs.id === left.node.attrs.id) return null;
          // The figure itself selected (its image clicked): not left yet.
          if (state.selection.node?.attrs.id === left.node.attrs.id) return null;
          let target = null;
          const taken = new Set();
          state.doc.forEach((n, offset) => {
            if (n.type.name !== "figure") return;
            if (n.attrs.key) taken.add(n.attrs.key);
            if (n.attrs.id === left.node.attrs.id) target = { n, offset };
          });
          if (!target || target.n.attrs.key || !target.n.textContent.trim()) return null;
          const key = figureKey(target.n.textContent, taken);
          return state.tr
            .setNodeMarkup(target.offset, undefined, { ...target.n.attrs, key })
            .setMeta("addToHistory", false)
            .setMeta(NO_TRACK, true);
        },
      }),
    ];
  },
});

// Where the template puts a figure's caption (step 7a-2b-2), for the LaTeX view's
// new figures too.
let captionAbove = false;
export const figureCaptionAbove = () => captionAbove;

// How the template numbers captions ("Fig. 1. ", "Figure 1: ") and whether it has two
// columns (the span badge shows only then).
export function setFigureStyle(element, { name = "Figure", separator = ": ", columns = 1, position = "below" } = {}) {
  captionAbove = position === "above";
  element.classList.toggle("sc-fig-above", captionAbove);
  element.style.setProperty("--sc-fig-name", JSON.stringify(`${name} `));
  element.style.setProperty("--sc-fig-sep", JSON.stringify(separator));
  element.classList.toggle("sc-two-columns", columns > 1);
}
