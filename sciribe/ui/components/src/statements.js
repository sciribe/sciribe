// Statements in the Word view (Phase 5 step 4b-1): a theorem, lemma, definition…, or a
// proof, as the paper sets them (amsthm): "Theorem 1 (Name)." in bold running into its
// text, the text in italics for theorem-like ones, a proof ending with ∎. Its kind and
// name are chosen in a bar above it; its text is paragraphs edited as any other, with
// equations and lists between them (step 4b-1b); a paragraph first, for its heading.
// Numbered as the template says: each kind its own counter, or one for all.

import { mergeAttributes, Node } from "@tiptap/core";
import { Plugin, PluginKey, TextSelection } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import { showToast } from "./fields.js";
import { blockPlace, selectOnFocus } from "./figure.js";
import { iconElement } from "./icons.js";
import { THEOREMS, inlineNodes } from "./latex_structures.js";
import { NO_TRACK, trackInserted } from "./track_edits.js";
import { renameFigureKey, rewriteRefs } from "./xref.js";

import { tx } from "./text.js";
const escapeRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
// References to `key` written with the old kind's name, with the new one's (step 4b-2):
// a Theorem made a Lemma is referred to as "Lemma 1".
const kindRewrite = (key, oldName, newName) => {
  const re = new RegExp(`(?<![A-Za-z])${escapeRe(oldName)}~(?=\\\\ref\\{\\s*${escapeRe(key)}\\s*\\})`, "g");
  return (text) => text.replace(re, `${newName}~`);
};

// The kinds Insert offers, in the bar's list; a statement written with another known
// environment (thm, claim…) keeps it, listed with them.
export const KINDS = ["theorem", "lemma", "corollary", "proposition", "definition", "remark", "example", "proof"];
const nameOf = (env) => THEOREMS[env]?.[0] || env;
const styleOf = (env) => THEOREMS[env]?.[1] || "plain";

let numbering = "separate";
/** The template's statement numbering: "separate" or "shared" (figure style). */
export function setStatementStyle(style) {
  numbering = style?.statementNumbering === "shared" ? "shared" : "separate";
}

const element = (tag, className, text) => {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text) el.textContent = text;
  return el;
};

// Each statement's number, as LaTeX counts them: proofs and statements pending deletion
// not counted.
function numbers(doc) {
  const counters = new Map();
  const out = new Map();
  doc.forEach((node, pos) => {
    if (node.type.name !== "statement") return;
    const { env, change } = node.attrs;
    if (env === "proof" || change?.kind === "deletion") return;
    const counter = numbering === "shared" ? "*" : env;
    const n = (counters.get(counter) || 0) + 1;
    counters.set(counter, n);
    out.set(pos, n);
  });
  return out;
}

function head(node, number) {
  const { env, title } = node.attrs;
  const style = styleOf(env);
  const el = element(style === "plain" || style === "definition" ? "b" : "i", "sc-st-head");
  el.contentEditable = "false";
  if (env === "proof") {
    if (title.trim()) el.append(...inlineNodes(title));
    else el.append("Proof");
  } else {
    el.append(`${nameOf(env)} ${number ?? ""}`.trim());
    if (title.trim()) el.append(" (", ...inlineNodes(title), ")");
  }
  el.append(". ");
  return el;
}

// The kind's dropdown: the app's own (as Citation style's), its list one of our menus.
let openMenu = null;
function closeMenu() {
  if (!openMenu) return;
  openMenu.button.setAttribute("aria-expanded", "false");
  openMenu.menu.remove();
  document.removeEventListener("mousedown", openMenu.outside, true);
  document.removeEventListener("keydown", openMenu.keys, true);
  openMenu = null;
}
/** The app's dropdown list under `button` (also the chart dialog's, step 6a-1). */
export function showMenu(button, items, current, onPick, refocus) {
  closeMenu();
  const menu = element("div", "sc-st-menu");
  menu.setAttribute("role", "menu");
  for (const [value, label] of items) {
    const item = element("button", `sc-st-menu-item${value === current ? " on" : ""}`);
    item.type = "button";
    item.setAttribute("role", "menuitemradio");
    item.setAttribute("aria-checked", String(value === current));
    const check = element("span", "sc-st-menu-check");
    if (value === current) check.append(iconElement("checkmark", 14));
    item.append(check, element("span", "", label));
    item.addEventListener("mousedown", (event) => event.preventDefault());
    item.addEventListener("click", () => {
      closeMenu();
      onPick(value);
      refocus();
    });
    menu.append(item);
  }
  document.body.append(menu);
  const r = button.getBoundingClientRect();
  menu.style.left = `${Math.min(r.left, window.innerWidth - menu.offsetWidth - 8)}px`;
  const below = r.bottom + 4;
  menu.style.top = `${below + menu.offsetHeight > window.innerHeight - 8 ? r.top - menu.offsetHeight - 4 : below}px`;
  button.setAttribute("aria-expanded", "true");
  const outside = (event) => {
    if (!menu.contains(event.target) && !button.contains(event.target)) closeMenu();
  };
  const keys = (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      closeMenu();
      refocus();
    }
  };
  document.addEventListener("mousedown", outside, true);
  document.addEventListener("keydown", keys, true);
  openMenu = { menu, button, outside, keys };
  menu.querySelector(".on")?.focus();
}

const statementsKey = new PluginKey("sciribeStatements");

export const Statement = Node.create({
  name: "statement",
  group: "block",
  content: "paragraph (paragraph | latexBlock | bulletList | orderedList)*",
  defining: true,
  isolating: true,
  addAttributes: () => ({
    env: { default: "theorem", parseHTML: (el) => el.getAttribute("data-env") || "theorem", renderHTML: (a) => ({ "data-env": a.env }) },
    title: { default: "", parseHTML: (el) => el.getAttribute("data-title") || "", renderHTML: (a) => (a.title ? { "data-title": a.title } : {}) },
    key: { default: "", parseHTML: (el) => el.getAttribute("data-key") || "", renderHTML: (a) => (a.key ? { "data-key": a.key } : {}) },
    // Pending as a whole with Track changes on, as a figure or table (step 3d).
    change: { default: null, rendered: false, keepOnSplit: false },
  }),
  parseHTML: () => [{ tag: "div.sc-statement[data-env]" }],
  renderHTML: ({ HTMLAttributes }) => ["div", mergeAttributes(HTMLAttributes, { class: "sc-statement" }), 0],
  addKeyboardShortcuts() {
    const inStatement = (state) => {
      const { $from } = state.selection;
      return $from.depth >= 2 && $from.node(1).type.name === "statement" ? { node: $from.node(1), pos: $from.before(1), $from } : null;
    };
    return {
      // Enter in an empty last paragraph: out of the statement, to a paragraph after it.
      Enter: ({ editor }) => {
        const found = inStatement(editor.state);
        if (!found || !editor.state.selection.empty) return false;
        const { node, pos, $from } = found;
        const para = $from.parent;
        // (Not in a list's item: there Enter ends the list, as anywhere.)
        if ($from.depth !== 2 || para.content.size || $from.index(1) !== node.childCount - 1 || node.childCount < 2) return false;
        const end = pos + node.nodeSize;
        const tr = editor.state.tr.delete($from.before(2), $from.after(2));
        const after = tr.mapping.map(end);
        tr.insert(after, editor.schema.nodes.paragraph.create());
        tr.setSelection(TextSelection.create(tr.doc, after + 1)).scrollIntoView();
        editor.view.dispatch(tr);
        return true;
      },
      // Backspace in an empty statement removes it (tracked as any deletion).
      Backspace: ({ editor }) => {
        const found = inStatement(editor.state);
        if (!found || !editor.state.selection.empty) return false;
        const { node, pos } = found;
        if (node.childCount !== 1 || node.content.size !== 2) return false;
        editor.view.dispatch(editor.state.tr.delete(pos, pos + node.nodeSize).scrollIntoView());
        return true;
      },
    };
  },
  addNodeView:
    () =>
    ({ node, editor, getPos }) => {
      const dom = element("div", "sc-statement");
      const set = (attrs) => {
        const pos = getPos();
        if (typeof pos !== "number") return;
        const now = editor.state.doc.nodeAt(pos);
        editor.view.dispatch(editor.state.tr.setNodeMarkup(pos, undefined, { ...now.attrs, ...attrs }).setMeta(NO_TRACK, true));
      };
      const bar = element("div", "sc-st-tools");
      bar.contentEditable = "false";
      const kind = element("button", "sc-dropdown sc-st-kind");
      kind.type = "button";
      kind.title = tx("editor.statements.the_kind_of_statement");
      kind.setAttribute("aria-label", tx("editor.statements.kind_of_statement"));
      kind.setAttribute("aria-haspopup", "menu");
      kind.setAttribute("aria-expanded", "false");
      const kindText = element("span", "sc-dropdown-text");
      const chevron = iconElement("chevron_down", 16);
      chevron.classList.add("sc-dropdown-chevron");
      kind.append(kindText, chevron);
      kind.addEventListener("mousedown", (event) => event.preventDefault()); // the cursor stays
      kind.addEventListener("click", () => {
        if (openMenu?.button === kind) return closeMenu();
        const env = current.attrs.env;
        const envs = KINDS.includes(env) ? KINDS : [...KINDS, env];
        const items = envs.map((e) => [e, KINDS.includes(e) ? nameOf(e) : `${nameOf(e)} (${e})`]);
        showMenu(kind, items, env, (picked) => setKind(picked), () => editor.view.focus());
      });
      // The kind changed: references to it say the new kind's name.
      const setKind = (env) => {
        const pos = getPos();
        if (typeof pos !== "number") return;
        const now = editor.state.doc.nodeAt(pos);
        const tr = editor.state.tr.setNodeMarkup(pos, undefined, { ...now.attrs, env });
        const key = now.attrs.key;
        if (key && env !== "proof") rewriteRefs(tr, kindRewrite(key, nameOf(now.attrs.env), nameOf(env)));
        editor.view.dispatch(tr.setMeta(NO_TRACK, true));
      };
      // The key cross-references use (as a table's): renaming it renames them.
      const keyBox = element("input", "sc-fig-key sc-st-key");
      keyBox.spellcheck = false;
      keyBox.placeholder = "key";
      keyBox.title = tx("editor.statements.key_for_cross_references_renaming");
      keyBox.setAttribute("aria-label", tx("editor.statements.statement_key"));
      const fitKey = () => (keyBox.style.width = `${Math.max(6, Math.min(24, keyBox.value.length + 1))}ch`);
      const commitKey = () => {
        const pos = getPos();
        if (typeof pos !== "number") return;
        const why = renameFigureKey(editor, pos, keyBox.value);
        if (why) {
          showToast(why);
          keyBox.value = current.attrs.key || "";
          fitKey();
        }
      };
      selectOnFocus(keyBox);
      keyBox.addEventListener("mousedown", (event) => event.stopPropagation());
      keyBox.addEventListener("input", fitKey);
      keyBox.addEventListener("keydown", (event) => {
        event.stopPropagation();
        if (event.key === "Enter" || event.key === "Escape") {
          event.preventDefault();
          if (event.key === "Enter") commitKey();
          else keyBox.value = current.attrs.key || "";
          fitKey();
          const pos = getPos();
          if (typeof pos === "number") editor.chain().focus().setTextSelection(pos + 2).run();
        }
      });
      keyBox.addEventListener("blur", () => {
        if (keyBox.value.trim() !== (current.attrs.key || "")) commitKey();
      });
      const name = element("input", "sc-st-name");
      name.placeholder = tx("editor.statements.name_optional");
      name.spellcheck = false;
      name.title = tx("editor.statements.its_name_shown_in_brackets");
      name.setAttribute("aria-label", tx("editor.statements.statement_name"));
      name.addEventListener("input", () => set({ title: name.value }));
      name.addEventListener("keydown", (event) => {
        event.stopPropagation();
        if (event.key === "Enter" || event.key === "Escape") {
          event.preventDefault();
          const pos = getPos();
          if (typeof pos === "number") editor.chain().focus().setTextSelection(pos + 2).run();
        }
      });
      name.addEventListener("mousedown", (event) => event.stopPropagation());
      bar.append(kind, name, keyBox);
      const content = element("div", "sc-st-content");
      dom.append(bar, content);
      let current = node;
      const draw = (n) => {
        current = n;
        dom.dataset.env = n.attrs.env;
        dom.dataset.style = styleOf(n.attrs.env);
        kindText.textContent = KINDS.includes(n.attrs.env) ? nameOf(n.attrs.env) : `${nameOf(n.attrs.env)} (${n.attrs.env})`;
        if (document.activeElement !== name) name.value = n.attrs.title || "";
        // A proof has no number to refer to: no key.
        keyBox.hidden = n.attrs.env === "proof";
        if (document.activeElement !== keyBox) {
          keyBox.value = n.attrs.key || "";
          fitKey();
        }
      };
      draw(node);
      return {
        dom,
        contentDOM: content,
        update(next) {
          if (next.type.name !== "statement") return false;
          draw(next);
          return true;
        },
        stopEvent: (event) => bar.contains(event.target),
        destroy: () => openMenu?.button === kind && closeMenu(),
        ignoreMutation: (m) => bar.contains(m.target) || (m.type === "attributes" && m.target === dom),
      };
    },
  addProseMirrorPlugins() {
    // The heading and number at the start of its text, ∎ at a proof's end, and the
    // statement holding the cursor marked (its bar shown).
    const build = (state) => {
      const decorations = [];
      const nums = numbers(state.doc);
      const { $from } = state.selection;
      const active = $from.depth >= 1 && $from.node(1).type.name === "statement" ? $from.before(1) : null;
      state.doc.forEach((node, pos) => {
        if (node.type.name !== "statement") return;
        const n = nums.get(pos);
        const { env, title } = node.attrs;
        decorations.push(
          Decoration.widget(pos + 2, () => head(node, n), { side: -1, key: `st:${env}:${n ?? ""}:${title}`, ignoreSelection: true }),
        );
        if (env === "proof") {
          // At the end of its last paragraph, or under its last equation or list (or
          // an empty paragraph: the cursor there between two widgets types elsewhere).
          const last = node.lastChild.type.name === "paragraph" && node.lastChild.content.size > 0;
          const at = pos + node.nodeSize - (last ? 2 : 1);
          const qed = () => element(last ? "span" : "div", last ? "sc-qed" : "sc-qed sc-qed-line", "∎");
          decorations.push(Decoration.widget(at, qed, { side: 1, key: last ? "qed" : "qed-line" }));
        }
        if (pos === active) decorations.push(Decoration.node(pos, pos + node.nodeSize, { class: "sc-st-active" }));
      });
      return DecorationSet.create(state.doc, decorations);
    };
    return [
      new Plugin({
        key: statementsKey,
        state: {
          init: (_, state) => build(state),
          apply: (tr, old, _o, state) => (tr.docChanged || tr.selectionSet || tr.getMeta(statementsKey) ? build(state) : old),
        },
        props: { decorations: (state) => statementsKey.getState(state) },
      }),
    ];
  },
});

/** The numbers drawn again after the template's numbering changed (step 7a-2b-2). */
export function restyleStatements(editor) {
  editor.view.dispatch(editor.state.tr.setMeta(statementsKey, true).setMeta("addToHistory", false));
}

/** Insert → Theorem/proof: a theorem at the cursor, its text to type (its kind and
 *  name in its bar); tracked as a whole with Track changes on. */
export function insertStatement(editor, env = "theorem") {
  const { state } = editor;
  const { $from, empty } = state.selection;
  const node = state.schema.nodes.statement.create({ env }, state.schema.nodes.paragraph.create());
  const top = $from.depth >= 1 ? $from.node(1) : null;
  const tr = state.tr;
  let at;
  if (empty && top?.type.name === "paragraph" && !top.content.size) {
    at = $from.before(1);
    tr.replaceWith(at, at + top.nodeSize, node);
  } else {
    at = blockPlace(state.doc, $from.pos);
    tr.insert(at, node);
  }
  // A paragraph after it when it is the last block, to go on writing.
  if (at + node.nodeSize >= tr.doc.content.size) tr.insert(at + node.nodeSize, state.schema.nodes.paragraph.create());
  tr.setSelection(TextSelection.create(tr.doc, at + 2)).setMeta(NO_TRACK, true).scrollIntoView();
  editor.view.dispatch(trackInserted(editor, tr));
  editor.view.focus();
  // Again once the menu that asked for it has faded out (it holds the focus till then).
  let tries = 0;
  const refocus = () => {
    const active = document.activeElement;
    if (!editor.view.hasFocus() && (!active || active === document.body || active.closest(".q-menu"))) editor.view.focus();
    if (++tries < 12) setTimeout(refocus, 60);
  };
  setTimeout(refocus, 60);
}
