// Page breaks in the Word view, taken from the PDF (PLAN.md §2.3).
//
// Python reads where each PDF page starts from SyncTeX and sends a list of
// { page, blockId, fraction }: the page starts `fraction` of the way through the
// block's text (0 = before the block). The editor shows a gap between page
// cards there, with "Page 2 of 4". Breaks follow the text while the user types
// and are replaced when the next PDF arrives.

import { Extension } from "@tiptap/core";
import { Plugin, PluginKey } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";

import { tx } from "./text.js";
const key = new PluginKey("sciribePageBreaks");

export const PageBreaks = Extension.create({
  name: "pageBreaks",

  addProseMirrorPlugins() {
    return [
      new Plugin({
        key,
        state: {
          init: () => ({ breaks: [], total: 0 }),
          apply(tr, value) {
            const meta = tr.getMeta(key);
            if (meta) return meta;
            if (!tr.docChanged || !value.breaks.length) return value;
            return {
              total: value.total,
              breaks: value.breaks.map((b) => ({ ...b, pos: tr.mapping.map(b.pos, b.inside ? 1 : -1) })),
            };
          },
        },
        props: {
          decorations(state) {
            const { breaks, total } = key.getState(state);
            const size = state.doc.content.size;
            const decos = breaks
              .filter((b) => b.pos >= 0 && b.pos <= size)
              .map((b) =>
                Decoration.widget(b.pos, () => gapElement(b.page, total, b.inside), {
                  side: b.inside ? 1 : -1,
                  key: `page-${b.page}-${total}-${b.inside ? "in" : "before"}`,
                  ignoreSelection: true,
                }),
              );
            return DecorationSet.create(state.doc, decos);
          },
        },
      }),
    ];
  },
});

function gapElement(page, total, inside) {
  // Inside a paragraph the gap must be inline content (a block-level span).
  const gap = document.createElement(inside ? "span" : "div");
  gap.className = "sc-page-gap";
  gap.contentEditable = "false";
  gap.setAttribute("aria-label", tx("editor.page_breaks.page_of", { page, total }));
  const label = document.createElement("span");
  label.className = "sc-page-label";
  label.textContent = tx("editor.page_breaks.page_of", { page, total });
  gap.appendChild(label);
  return gap;
}

// Turn { page, blockId, fraction } into document positions.
export function setPageBreaks(editor, breaks, total) {
  const { doc } = editor.state;
  const blocks = new Map();
  doc.forEach((node, pos) => {
    if (node.attrs?.id) blocks.set(node.attrs.id, { node, pos });
  });
  const resolved = [];
  for (const b of breaks || []) {
    const block = blocks.get(b.blockId);
    if (!block) continue;
    const hasText = block.node.type.name !== "latexBlock";
    const inner = b.fraction > 0 && hasText ? positionInText(block, b.fraction) : null;
    resolved.push(inner == null ? { page: b.page, pos: block.pos, inside: false } : { page: b.page, pos: inner, inside: true });
  }
  const tr = editor.state.tr.setMeta(key, { breaks: resolved, total: total || 0 }).setMeta("addToHistory", false);
  editor.view.dispatch(tr);
}

// The position `fraction` of the way through a paragraph's text as the PDF
// prints it (pending deletions are not printed), moved to the next word start.
// For a list, the text of all its items is counted together.
function positionInText({ node, pos }, fraction) {
  const parts = [];
  node.descendants((child, offset) => {
    if (!child.isText) return;
    if (child.marks.some((m) => m.type.name === "deletion")) return;
    parts.push({ text: child.text, pos: pos + 1 + offset });
  });
  const total = parts.reduce((n, p) => n + p.text.length, 0);
  if (!total) return null;
  let target = Math.round(total * fraction);
  const joined = parts.map((p) => p.text).join("");
  // Start the new page at the beginning of a word.
  while (target < total && target > 0 && !/\s/.test(joined[target - 1])) target++;
  if (target <= 0 || target >= total) return null;
  for (const p of parts) {
    if (target <= p.text.length) return p.pos + target;
    target -= p.text.length;
  }
  return null;
}
