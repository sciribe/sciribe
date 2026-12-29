// The References section (PLAN.md §3, step 2): added by the user like an opening
// field (+ References, greyed until the paper cites one of its references), always at
// the end of the body. Its heading is text in the template's section-heading style;
// the list under it is drawn from the paper's references by citeproc (citations.js)
// and can be selected and copied but not typed in. ✕ removes the section (never the
// references); it goes by itself when nothing it could list is cited any more.
import { Extension, Node } from "@tiptap/core";
import { Plugin, PluginKey } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import { NO_TRACK } from "./track_edits.js";
import { showToast } from "./fields.js";

import { tx } from "./text.js";
const KEY = new PluginKey("sciribeReferences");
export const REFRESH = "sciribeReferencesRefresh"; // a transaction meta: references changed

export function findSection(doc) {
  let found = null;
  doc.forEach((node, pos) => {
    if (node.type.name === "references") found = { node, pos };
  });
  return found;
}

// The node: the heading's text as its content; the list is part of the node view.
const ReferencesSection = Node.create({
  name: "references",
  content: "inline*",
  defining: true,
  isolating: true,
  parseHTML: () => [{ tag: "section[data-references]" }],
  renderHTML: () => ["section", { "data-references": "" }, ["h1", 0]],
});

/**
 * The node (with its view), the + References button and the rules, as two TipTap
 * extensions. `info()` gives { name: the
 * section's name for its tag and the default heading, heading: the text to add it
 * with (the last one used) }; `citesAny(doc)` whether the paper cites one of its
 * references; `onEntry(key)` a click on an entry.
 */
export function referencesSection({ info, citesAny, onEntry }) {
  const view =
    () =>
    ({ node, editor, getPos }) => {
      const dom = document.createElement("div");
      dom.className = "sc-refs-section";
      if (node.attrs.id) dom.dataset.id = node.attrs.id;
      const tag = document.createElement("span");
      tag.className = "sc-field-tag";
      tag.contentEditable = "false";
      tag.append(info().name);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "✕";
      remove.title = tx("editor.references_section.remove_the_section_the_references", { value: info().name.toLowerCase() });
      remove.setAttribute("aria-label", remove.title);
      remove.addEventListener("mousedown", (e) => e.preventDefault());
      remove.addEventListener("click", () => removeSection(editor, getPos(), info().name));
      tag.append(remove);
      const heading = document.createElement("h1");
      heading.className = "sc-refs-heading";
      const list = document.createElement("div");
      list.className = "sc-refs-list";
      list.contentEditable = "false";
      list.addEventListener("click", (event) => {
        const entry = event.target.closest?.("[data-key]");
        if (entry && !window.getSelection()?.toString()) onEntry?.(entry.dataset.key);
      });
      dom.append(tag, heading, list);
      dom.sciribeList = list;
      editor.sciribeCitations?.refreshSoon(); // its list, drawn with the chips
      return {
        dom,
        contentDOM: heading,
        update(next) {
          if (next.type.name !== "references") return false;
          if (next.attrs.id) dom.dataset.id = next.attrs.id;
          return true;
        },
        stopEvent: (event) => tag.contains(event.target) || list.contains(event.target),
        ignoreMutation: (m) => m.type !== "selection" && !heading.contains(m.target),
      };
    };

  const button = (pos, enabled) =>
    Decoration.widget(
      pos,
      (pmView) => {
        const row = document.createElement("div");
        row.className = "sc-field-add sc-refs-add";
        row.contentEditable = "false";
        const add = document.createElement("button");
        add.type = "button";
        add.textContent = `+ ${info().name}`;
        add.title = enabled ? tx("editor.references_section.add_the_section", { value: info().name.toLowerCase() }) : tx("editor.references_section.cite_a_paper_from_the");
        add.setAttribute("aria-disabled", enabled ? "false" : "true");
        add.addEventListener("mousedown", (e) => e.preventDefault());
        add.addEventListener("click", () => {
          if (add.getAttribute("aria-disabled") === "true") return;
          addSection(pmView, info().heading || info().name);
        });
        row.append(add);
        return row;
      },
      { side: 1, key: `refs-add-${enabled}`, ignoreSelection: true, stopEvent: () => true },
    );

  const rules = Extension.create({
    name: "sciribeReferences",
    addProseMirrorPlugins: () => [
      new Plugin({
        key: KEY,
        // The section goes when nothing it could list is cited any more (a citation
        // deleted, or its reference removed from the paper); with the edit, so Undo
        // brings both back.
        appendTransaction(transactions, _old, state) {
          if (!transactions.some((tr) => tr.docChanged || tr.getMeta(REFRESH))) return null;
          const section = findSection(state.doc);
          if (!section || citesAny(state.doc)) return null;
          return state.tr.delete(section.pos, section.pos + section.node.nodeSize).setMeta(NO_TRACK, true);
        },
        props: {
          // + References at the end of the body while there is no section.
          decorations(state) {
            if (findSection(state.doc)) return null;
            return DecorationSet.create(state.doc, [button(state.doc.content.size, citesAny(state.doc))]);
          },
        },
      }),
    ],
  });
  return [ReferencesSection.extend({ addNodeView: view }), rules];
}

function addSection(view, text) {
  const { state } = view;
  if (findSection(state.doc)) return;
  const type = state.schema.nodes.references;
  const node = type.create(null, text ? state.schema.text(text) : null);
  const at = state.doc.content.size;
  // Adding the section is not a tracked change, as adding a field isn't.
  view.dispatch(state.tr.insert(at, node).setMeta(NO_TRACK, true).scrollIntoView());
}

function removeSection(editor, pos, name) {
  const node = editor.state.doc.nodeAt(pos);
  if (node?.type.name !== "references") return;
  editor.view.dispatch(editor.state.tr.delete(pos, pos + node.nodeSize).setMeta(NO_TRACK, true));
  showToast(tx("editor.references_section.removed", { name }), tx("editor.references_section.undo"), () => editor.chain().focus().undo().run());
}
