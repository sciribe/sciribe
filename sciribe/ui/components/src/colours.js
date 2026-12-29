// Text colour and highlight from the fixed palette (PLAN.md §2.2.1).
//
// The mark stores the palette name; the hex value comes from the palette that
// Python sends (core/document/colours.py). Pasted colours from other programs
// are not kept: only our own data attributes are read back.

import { Mark } from "@tiptap/core";

let palette = { text: [], highlight: [] };

export function setPalette(value) {
  if (value) palette = value;
}

function hexFor(kind, name) {
  return palette[kind].find((c) => c.name === name)?.hex;
}

export const TextColor = Mark.create({
  name: "textColor",
  addAttributes: () => ({ color: { default: null } }),
  parseHTML: () => [{ tag: "span[data-color]", getAttrs: (el) => ({ color: el.getAttribute("data-color") }) }],
  renderHTML: ({ mark }) => [
    "span",
    { "data-color": mark.attrs.color, class: "sc-color", style: `color:${hexFor("text", mark.attrs.color) || "inherit"}` },
    0,
  ],
});

export const Highlight = Mark.create({
  name: "highlight",
  addAttributes: () => ({ color: { default: null } }),
  parseHTML: () => [{ tag: "mark[data-highlight]", getAttrs: (el) => ({ color: el.getAttribute("data-highlight") }) }],
  renderHTML: ({ mark }) => [
    "mark",
    {
      "data-highlight": mark.attrs.color,
      class: "sc-highlight",
      style: `background:${hexFor("highlight", mark.attrs.color) || "transparent"}`,
    },
    0,
  ],
});

// kind: "text" or "highlight"; name: a palette name, or null to remove.
export function applyColour(editor, kind, name) {
  const mark = kind === "text" ? "textColor" : "highlight";
  const chain = editor.chain().focus();
  return (name ? chain.setMark(mark, { color: name }) : chain.unsetMark(mark)).run();
}
