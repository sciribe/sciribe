// The Assets tab of the right panel (Phase 5 step 5a): the paper's numbered blocks,
// grouped by type (figures, tables, equations, algorithms, theorems), each with a small
// preview, its number as the paper prints it, its caption (or name) and key edited in
// place, and how many cross-references use it; a click on a row goes to it. Drawn from
// the view shown, live, into the panel's host (.sc-assets-host): the Word view's
// document, or the LaTeX view's text (step 5c, latex_assets.js).

import katex from "katex";
import { withCaption } from "./algorithms.js";
import { setEquationSource } from "./equations.js";
import { imageSource, insertFigures, selectOnFocus, windowId } from "./figure.js";
import { showToast } from "./fields.js";
import { iconElement } from "./icons.js";
import { latexAssets } from "./latex_assets.js";
import { THEOREMS } from "./latex_structures.js";
import { NO_TRACK } from "./track_edits.js";
import { parseXref, renameAlgorithmKey, renameEquationKey, renameFigureKey, targetLabel, wordTargets } from "./xref.js";

import { tx } from "./text.js";
const GROUPS = [
  ["figure", tx("editor.assets_tab.figures")],
  ["table", tx("editor.assets_tab.tables")],
  ["equation", tx("editor.assets_tab.equations")],
  ["algorithm", tx("editor.assets_tab.algorithms")],
  ["statement", tx("editor.assets_tab.theorems")],
];
let chartRefs = new Set(); // the paper's charts (step 6b-1), from the last list of files
const ICON = { table: "table", algorithm: "flowchart", statement: "book_open", figure: "image" };

const element = (tag, className, text) => {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
};

// The block with this id now, and where: rows keep ids, as places move while typing.
function byId(doc, id) {
  let found = null;
  doc.descendants((node, pos) => {
    if (found) return false;
    if (node.attrs?.id === id && node.type.name !== "text") found = { node, pos };
    return !found;
  });
  return found;
}

// A caption's text when it is plain text (no citation, maths, chip or formatting):
// only those are edited here; others in the paper.
function plainCaption(node) {
  let plain = true;
  node.forEach((child) => {
    if (!child.isText || child.marks.length) plain = false;
  });
  return plain ? node.textContent : null;
}

// How many cross-references use each key.
function uses(doc) {
  const out = new Map();
  doc.descendants((node) => {
    if (node.type.name !== "latexInline") return true;
    const x = parseXref(node.attrs.source || "");
    if (x) out.set(x.key, (out.get(x.key) || 0) + 1);
    return false;
  });
  return out;
}

// The image files a block of the paper shows (a figure, or LaTeX naming its file).
function filesInUse(doc) {
  const used = new Set();
  const sources = [];
  doc.descendants((node) => {
    if (node.type.name === "figure" && node.attrs.asset) used.add(node.attrs.asset);
    if (node.type.name === "latexBlock" || node.type.name === "latexInline") sources.push(node.attrs.source || "");
    return true;
  });
  return { has: (ref) => used.has(ref) || sources.some((s) => s.includes(ref)) };
}

const size = (bytes) => (bytes >= 1 << 20 ? `${(bytes / (1 << 20)).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);

/** The tab, for the editor: { refresh(), refreshSoon() }. `style` the paper's names;
 *  `latexView()` the LaTeX view's editor while it is shown, else null (step 5c). */
export function assetsTab(editor, style, latexView = () => null) {
  let timer = 0;
  let stale = true;
  const host = () => document.querySelector(".sc-assets-host");
  const shown = (h) => h && h.offsetParent !== null;

  function goTo(t) {
    const found = byId(editor.state.doc, t.id);
    const pos = found ? found.pos : t.pos;
    const chain = editor.chain().focus();
    if (t.kind === "equation" || t.kind === "algorithm") chain.setNodeSelection(pos);
    else if (t.kind === "statement" || t.kind === "table") chain.setTextSelection(pos + 2); // in its first line, its caption
    else chain.setTextSelection(pos + 1);
    chain.scrollIntoView().run();
  }

  // The caption (or a statement's name) edited here, into the paper.
  function setCaption(t, text) {
    const found = byId(editor.state.doc, t.id);
    if (!found) return;
    const { node, pos } = found;
    const { state } = editor;
    if (t.kind === "figure") {
      const tr = state.tr.replaceWith(pos + 1, pos + 1 + node.content.size, text ? state.schema.text(text) : []);
      editor.view.dispatch(tr);
    } else if (t.kind === "table") {
      const cap = node.child(0);
      const tr = state.tr.replaceWith(pos + 2, pos + 2 + cap.content.size, text ? state.schema.text(text) : []);
      editor.view.dispatch(tr);
    } else if (t.kind === "algorithm") {
      setEquationSource(editor, pos, withCaption(node.attrs.source, text));
    } else if (t.kind === "statement") {
      editor.view.dispatch(state.tr.setNodeMarkup(pos, undefined, { ...node.attrs, title: text }).setMeta(NO_TRACK, true));
    }
  }

  // The key renamed here, every reference with it; why not, or null.
  function setKey(t, key) {
    const found = byId(editor.state.doc, t.id);
    if (!found) return null;
    if (t.kind === "equation") return renameEquationKey(editor, found.pos, key);
    if (t.kind === "algorithm") return renameAlgorithmKey(editor, found.pos, key);
    return renameFigureKey(editor, found.pos, key);
  }

  // An equation's key is edited here when it has one number (as in its box).
  const equationKeyed = (t) => {
    const found = byId(editor.state.doc, t.id);
    return Boolean(found && /^\s*\\begin\{equation\}/.test(found.node.attrs.source || ""));
  };

  function preview(t, src) {
    const box = element("span", `sc-asset-thumb sc-asset-thumb-${t.kind}`);
    if (t.kind === "figure") {
      const asset = src.imageRef(t);
      if (asset) {
        const img = element("img");
        img.alt = "";
        imageSource(asset).then((src) => {
          if (src) img.src = src;
          else box.replaceChildren(iconElement("image", 18));
        });
        box.append(img);
      } else box.append(iconElement("image", 18));
    } else if (t.kind === "equation") {
      try {
        box.innerHTML = katex.renderToString(t.text || "", { throwOnError: false, output: "html" });
      } catch {
        box.textContent = t.text;
      }
    } else box.append(iconElement(ICON[t.kind], 18));
    return box;
  }

  // Remove from paper (step 5b): the block goes (tracked when Track changes is on, as
  // deleting it there is); an image's file stays, listed below.
  function removeBlock(t) {
    const found = byId(editor.state.doc, t.id);
    if (!found) return;
    editor.view.dispatch(editor.state.tr.delete(found.pos, found.pos + found.node.nodeSize));
  }

  // The Word view's side of the list; latex_assets.js has the LaTeX view's.
  const word = {
    view: "word",
    targets: () => wordTargets(editor.state.doc, style),
    uses: () => uses(editor.state.doc),
    inUse: (ref) => filesInUse(editor.state.doc).has(ref),
    goTo,
    caption(t) {
      const node = byId(editor.state.doc, t.id)?.node;
      if (!node) return null;
      if (t.kind === "figure") return plainCaption(node);
      if (t.kind === "table") return plainCaption(node.child(0));
      if (t.kind === "algorithm") return t.text;
      return node.attrs.title || "";
    },
    setCaption,
    keyEditable: (t) => t.kind !== "equation" || equationKeyed(t),
    setKey,
    imageRef: (t) => byId(editor.state.doc, t.id)?.node.attrs.asset || "",
    remove: removeBlock,
    insertFile(ref, key) {
      insertFigures(editor, [ref], null, key ? { key } : {});
      editor.commands.focus();
    },
  };

  function row(t, used, src) {
    const el = element("div", "sc-asset-row");
    el.dataset.kind = t.kind;
    el.title = tx("editor.assets_tab.click_to_go_there");
    el.addEventListener("click", (event) => {
      if (event.target.closest("input, button")) return;
      src.goTo(t);
    });
    const remove = element("button", "sc-asset-remove");
    remove.type = "button";
    remove.title = t.kind === "equation" ? tx("editor.assets_tab.remove_the_equation_from_the") : t.kind === "figure" ? tx("editor.assets_tab.remove_from_paper_its_image") : tx("editor.assets_tab.remove_from_paper");
    remove.setAttribute("aria-label", tx("editor.assets_tab.remove_from_paper"));
    remove.append(iconElement("dismiss", 14));
    remove.addEventListener("click", () => src.remove(t));
    el.append(preview(t, src));
    const body = element("div", "sc-asset-body");
    const top = element("div", "sc-asset-top");
    top.append(element("span", "sc-asset-label", targetLabel(t, style)));
    // The caption, or a theorem's name; an equation shows its maths in the preview.
    if (t.kind !== "equation") {
      const value = src.caption(t);
      if (value === null) {
        const text = element("span", "sc-asset-caption sc-asset-fixed", t.text);
        text.title = tx("editor.assets_tab.it_has_citations_maths_or");
        top.append(text);
      } else {
        const input = element("input", "sc-asset-caption");
        input.value = value;
        input.placeholder = t.kind === "statement" ? tx("editor.assets_tab.name_optional") : tx("editor.assets_tab.caption");
        input.setAttribute("aria-label", t.kind === "statement" ? tx("editor.assets_tab.name") : tx("editor.assets_tab.caption"));
        input.spellcheck = true;
        input.addEventListener("input", () => src.setCaption(t, input.value));
        input.addEventListener("keydown", (event) => {
          event.stopPropagation();
          if (event.key === "Enter" || event.key === "Escape") input.blur();
        });
        top.append(input);
      }
    }
    body.append(top);
    const bottom = element("div", "sc-asset-bottom");
    const chart = t.kind === "figure" && chartRefs.has(src.imageRef(t));
    const kind = t.kind === "statement" ? THEOREMS[t.env]?.[0] || "Theorem" : chart ? tx("editor.assets_tab.chart") : { figure: tx("editor.assets_tab.figure"), table: tx("editor.assets_tab.table"), equation: tx("editor.assets_tab.equation"), algorithm: tx("editor.assets_tab.algorithm") }[t.kind];
    bottom.append(element("span", "sc-asset-type", kind));
    const keyed = src.keyEditable(t);
    if (keyed) {
      const key = element("input", "sc-asset-key");
      key.value = t.key;
      key.placeholder = tx("editor.assets_tab.no_key_yet");
      key.spellcheck = false;
      key.title = tx("editor.assets_tab.key_for_cross_references_renaming");
      key.setAttribute("aria-label", tx("editor.assets_tab.key"));
      const fit = () => (key.style.width = `${Math.max(12, Math.min(32, key.value.length + 2))}ch`);
      fit();
      key.addEventListener("input", fit);
      selectOnFocus(key);
      const commit = () => {
        if (key.value.trim() === t.key) return;
        const why = src.setKey(t, key.value);
        if (why) {
          showToast(why);
          key.value = t.key;
        }
      };
      key.addEventListener("keydown", (event) => {
        event.stopPropagation();
        if (event.key === "Enter") key.blur();
        else if (event.key === "Escape") {
          key.value = t.key;
          key.blur();
        }
      });
      key.addEventListener("blur", commit);
      bottom.append(key);
    } else {
      const key = element("span", "sc-asset-key sc-asset-fixed", t.key || tx("editor.assets_tab.no_key"));
      key.title = tx("editor.assets_tab.a_line_of_a_longer");
      bottom.append(key);
    }
    const n = used.get(t.key) || 0;
    bottom.append(element("span", `sc-asset-uses${n ? "" : " none"}`, n ? tx("editor.assets_tab.used", { n }) : tx("editor.assets_tab.not_referenced")));
    body.append(bottom);
    el.append(body, remove);
    return el;
  }

  // A file kept in the paper that no block shows (step 5b): Insert it again (with
  // its figure's last key, when no other item has taken it, so the references to it
  // work again), or Delete it for good, asked first in the row.
  function fileRow(file, used, taken, src) {
    const el = element("div", "sc-asset-row sc-asset-file");
    el.dataset.ref = file.ref;
    const thumb = element("span", "sc-asset-thumb");
    const img = element("img");
    img.alt = "";
    imageSource(file.ref).then((src) => (src ? (img.src = src) : thumb.replaceChildren(iconElement("image", 18))));
    thumb.append(img);
    const body = element("div", "sc-asset-body");
    const top = element("div", "sc-asset-top");
    top.append(element("span", "sc-asset-name", file.name));
    const bottom = element("div", "sc-asset-bottom");
    bottom.append(element("span", "sc-asset-type", size(file.size)));
    if (file.key) bottom.append(element("span", "sc-asset-key sc-asset-fixed", file.key));
    const refs = file.key ? used.get(file.key) || 0 : 0;
    if (refs) bottom.append(element("span", "sc-asset-uses warn", tx("editor.assets_tab.reference_to_it", { refs, value: refs > 1 ? "s" : "" })));
    const actions = element("span", "sc-asset-actions");
    const button = (label, cls, handler) => {
      const b = element("button", cls, label);
      b.type = "button";
      b.addEventListener("click", handler);
      return b;
    };
    const bar = element("div", "sc-asset-askbar");
    const normal = () => {
      bar.remove();
      actions.replaceChildren(
        button(tx("common.insert"), "btn sc-asset-insert", () => {
          src.insertFile(file.ref, file.key && !taken.has(file.key) ? file.key : "");
        }),
        button(tx("common.delete"), "btn sc-asset-delete", ask),
      );
    };
    // Asked on a line of its own under the row, the row's buttons hidden meanwhile.
    function ask() {
      const warn = refs ? tx("editor.assets_tab.cross_reference_still_use_its", { refs, value: refs > 1 ? "s" : "", value_2: refs > 1 ? "" : "s" }) : "";
      actions.replaceChildren();
      const buttons = element("span", "sc-asset-actions");
      buttons.append(
        button(tx("common.delete"), "btn sc-asset-delete-yes", async () => {
          await fetch(`/asset/${windowId()}/${file.id}`, { method: "DELETE" });
          refresh(true);
        }),
        button(tx("common.cancel"), "btn", normal),
      );
      bar.replaceChildren(element("span", "sc-asset-ask", tx("editor.assets_tab.delete_for_good", { name: file.name, warn })), buttons);
      body.append(bar);
    }
    normal();
    top.append(actions);
    body.append(top, bottom);
    el.append(thumb, body);
    return el;
  }

  // The paper's files, from the window's paper (asked each time the list is drawn).
  async function files() {
    try {
      const reply = await fetch(`/assets/${windowId()}`);
      return (await reply.json()).assets || [];
    } catch {
      return [];
    }
  }

  async function refresh(force = false) {
    timer = 0;
    const h = host();
    if (!shown(h)) {
      stale = true;
      return;
    }
    // Not while a field here is being typed in: when it is left.
    const typing = h.contains(document.activeElement) && document.activeElement.matches("input");
    if (!force && (typing || h.querySelector(".sc-asset-ask"))) {
      stale = true;
      return;
    }
    stale = false;
    const cm = latexView();
    const src = cm ? latexAssets(cm, style) : word;
    const all = await files();
    const everything = src.targets();
    const targets = everything.filter((t) => t.kind !== "section");
    const taken = new Set(everything.map((t) => t.key).filter(Boolean));
    const used = src.uses();
    // Charts are edited from their figure: a version no figure shows isn't offered.
    chartRefs = new Set(all.filter((f) => f.chart).map((f) => f.ref));
    const loose = all.filter((f) => !f.chart && !src.inUse(f.ref));
    if (!targets.length && !loose.length) {
      h.replaceChildren(element("p", "sc-assets-empty", tx("editor.assets_tab.no_figures_tables_equations_algorithms")));
      return;
    }
    const scroll = h.scrollTop;
    const parts = [];
    for (const [kind, title] of GROUPS) {
      const items = targets.filter((t) => t.kind === kind);
      if (!items.length) continue;
      parts.push(element("div", "sc-assets-group", `${title} · ${items.length}`));
      for (const t of items) parts.push(row(t, used, src));
    }
    if (loose.length) {
      const head = element("div", "sc-assets-group", tx("editor.assets_tab.files_not_in_the_paper", { length: loose.length }));
      head.title = tx("editor.assets_tab.files_not_in_paper_title");
      parts.push(head);
      for (const f of loose) parts.push(fileRow(f, used, taken, src));
    }
    h.replaceChildren(...parts);
    h.scrollTop = scroll;
  }

  const refreshSoon = () => {
    if (!timer) timer = setTimeout(refresh, 250);
  };
  document.addEventListener("focusout", (event) => {
    const h = host();
    if (stale && h && h.contains(event.target)) setTimeout(() => !(h.contains(document.activeElement) && document.activeElement.matches("input")) && refreshSoon(), 0);
  });
  editor.on("update", refreshSoon);
  return { refresh, refreshSoon };
}

