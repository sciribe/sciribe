// Literature review's place in the Word view (PLAN.md §2.4, §12 step 9): one section
// per paper holds the Literature review role (chosen; stored on its heading). While
// none does, a button on the candidates (names that match the role, Background, the
// section that held it last) with the cursor in them; once one does, the button only
// there, with Reset role. The section's citations are the review's memory.

import { Extension } from "@tiptap/core";
import { Plugin, PluginKey, TextSelection } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import { markPending, textWithPositions } from "./pending.js";
import { countWords } from "./words.js";
import { hasName, headingRole, ROLES } from "./field_ai.js";
import { parseCite } from "./citations.js";
import { NO_TRACK } from "./track_edits.js";

import { tx } from "./text.js";
const KEY = new PluginKey("sciribeReviewEntry");
export const REVIEW_ROLE = "related_work";

// Each section with where it ends: the next heading at its level or above, the
// References section, or the paper's end. `sections()`: field_ai.js's, with roles.
export function sectionSpans(doc, sections) {
  const blocks = [];
  doc.forEach((node, pos) => blocks.push({ node, pos }));
  const refs = blocks.find((b) => b.node.type.name === "references");
  const limit = refs ? refs.pos : doc.content.size;
  return sections
    .filter((s) => s.heading && Number.isInteger(s.pos))
    .map((s) => {
      const next = blocks.find((b) => b.pos > s.pos && b.node.type.name === "heading" && (b.node.attrs.level || 1) <= s.level);
      const node = doc.nodeAt(s.pos);
      return { ...s, end: Math.min(next ? next.pos : limit, limit), headingEnd: s.pos + (node ? node.nodeSize : 0) };
    });
}

// The headings alone (cheap: no section text), for the button; `names` the role names
// (with `review_candidate`, names that make a heading a candidate only). The same doc
// gives the same list.
let lastDoc = null;
let lastHeadings = [];
function headingsOf(doc, names) {
  if (doc === lastDoc) return lastHeadings;
  const out = [];
  doc.forEach((node, pos) => {
    if (node.type.name !== "heading") return;
    out.push({
      pos,
      id: node.attrs.id,
      level: node.attrs.level || 1,
      heading: node.textContent,
      chosen: node.attrs.role || "",
      lastReview: Boolean(node.attrs.lastReview),
    });
  });
  lastDoc = doc;
  lastHeadings = out;
  return out;
}

/** The section holding the role, else the candidates; `sections` with `chosen`,
 * `heading`, `lastReview`. */
export function reviewPlaces(sections, names) {
  const holder = sections.find((s) => s.chosen === REVIEW_ROLE) || null;
  if (holder) return { holder, candidates: [] };
  // A heading given another of the paper's roles (Methods…) in the outline is not one;
  // a custom role (*background*) or *No role* doesn't say it isn't.
  const candidates = sections.filter(
    (s) =>
      s.heading &&
      !(ROLES.includes(s.chosen) && s.chosen !== REVIEW_ROLE) &&
      (s.lastReview || headingRole(s.heading, names) === REVIEW_ROLE || hasName(s.heading, names.review_candidate)),
  );
  return { holder: null, candidates };
}

// The section the cursor is in among `list` (the innermost).
function placeAt(state, list) {
  const at = state.selection.head;
  return sectionSpans(state.doc, list).filter((s) => s.pos <= at && at <= s.end).at(-1) || null;
}

// The citation keys in a section (pending deletions left out).
function citedIn(doc, from, to) {
  const keys = new Set();
  doc.nodesBetween(from, to, (node) => {
    if (node.type.name !== "latexInline") return true;
    if (!node.marks.some((m) => m.type.name === "deletion")) for (const k of parseCite(node.attrs.source)?.keys || []) keys.add(k);
    return false;
  });
  return [...keys];
}

// Each key cited outside [from, to) with the heading of the section citing it first
// (step 9e-1: a card says *cited in “Introduction”*).
function citedElsewhere(doc, from, to) {
  const out = {};
  let heading = "";
  doc.forEach((node, pos) => {
    if (node.type.name === "heading") {
      heading = node.textContent;
      return;
    }
    if (pos >= from && pos < to) return;
    for (const k of citedIn(doc, pos, pos + node.nodeSize)) if (!(k in out)) out[k] = heading;
  });
  return out;
}

/** The button: `names()` the role names, `onOpen(id)` a click, `onReset(id)` Reset role. */
// `busy()`: why the buttons are greyed while a review runs (its search, judging or
// writing), else "".
export function reviewEntry({ names, onOpen, onReset, busy = () => "" }) {
  return Extension.create({
    name: "reviewEntry",
    addProseMirrorPlugins() {
      return [
        new Plugin({
          key: KEY,
          props: {
            decorations(state) {
              const { holder, candidates } = reviewPlaces(headingsOf(state.doc, names()), names());
              const s = placeAt(state, holder ? [holder] : candidates);
              if (!s) return null;
              const cited = holder ? citedIn(state.doc, s.headingEnd, s.end).length : 0;
              const why = busy();
              const widget = () => {
                const box = document.createElement("span");
                box.className = "sc-review-entry";
                box.contentEditable = "false";
                const button = (text, title, run, cls = "") => {
                  const b = document.createElement("button");
                  b.type = "button";
                  b.className = cls;
                  b.textContent = text;
                  b.title = title;
                  b.setAttribute("aria-label", title);
                  b.addEventListener("mousedown", (e) => e.preventDefault());
                  b.addEventListener("click", run);
                  if (why) {
                    b.disabled = true;
                    b.title = why;
                  }
                  box.append(b);
                };
                button(
                  cited ? tx("editor.review_entry.literature_review_cited", { cited }) : tx("editor.review_entry.literature_review"),
                  holder
                    ? tx("editor.review_entry.your_paper_s_literature_review")
                    : tx("editor.review_entry.search_the_state_of_the"),
                  () => onOpen(s.id || ""),
                );
                if (holder) button(tx("editor.review_entry.reset_role"), tx("editor.review_entry.this_section_stops_being_your"), () => onReset(s.id || ""), "sc-review-reset");
                return box;
              };
              return DecorationSet.create(state.doc, [
                Decoration.widget(s.headingEnd - 1, widget, { side: 1, key: `review-${s.id}-${holder ? cited : "c"}-${why ? "busy" : ""}`, ignoreSelection: true }),
              ]);
            },
          },
        }),
      ];
    },
  });
}

// Give a heading a role (the outline's menu, the dialog's Continue, Reset role): a
// choice, not an edit to review; Undo puts it back. The Literature review role has one
// holder: given to a heading, it leaves the others; taken from its holder, that one
// stays a candidate (lastReview), the only one.
export function chooseRole(editor, pos, role) {
  const { doc } = editor.state;
  const node = doc.nodeAt(pos);
  if (!node || node.type.name !== "heading") return false;
  const tr = editor.state.tr;
  const wasHolder = node.attrs.role === REVIEW_ROLE;
  doc.forEach((other, at) => {
    if (other.type.name !== "heading" || at === pos) return;
    const attrs = { ...other.attrs };
    if (role === REVIEW_ROLE && attrs.role === REVIEW_ROLE) attrs.role = null;
    if ((role === REVIEW_ROLE || wasHolder) && attrs.lastReview) attrs.lastReview = null;
    if (attrs.role !== other.attrs.role || attrs.lastReview !== other.attrs.lastReview) tr.setNodeMarkup(at, null, attrs);
  });
  const lastReview = role === REVIEW_ROLE ? null : wasHolder && role !== REVIEW_ROLE ? true : node.attrs.lastReview;
  tr.setNodeMarkup(pos, null, { ...node.attrs, role: role || null, lastReview: lastReview || null });
  editor.view.dispatch(tr.setMeta(NO_TRACK, true));
  return true;
}

const headingPos = (doc, id) => {
  let at = -1;
  doc.forEach((node, pos) => {
    if (at < 0 && node.type.name === "heading" && node.attrs.id === id) at = pos;
  });
  return at;
};

/** Continue: the heading `id` becomes the paper's literature review. */
export const setReviewSection = (editor, id) => {
  const at = headingPos(editor.state.doc, id);
  return at >= 0 && chooseRole(editor, at, REVIEW_ROLE);
};

/** Reset role on the heading `id`. */
export const resetReviewSection = (editor, id) => {
  const at = headingPos(editor.state.doc, id);
  return at >= 0 && chooseRole(editor, at, null);
};

// What the dialog shows (step 9a-1): the section it is for — the one holding the role;
// else the candidate `id` (its button), the one around the LaTeX view's cursor
// (`heading`), the one at the cursor, or the first — with its words and citations and
// the text selected in it; whether it holds the role already; the introduction; the
// keywords. `target` null: no section holds the role and none is a candidate.
export function reviewData(editor, sections, names, { id = "", heading = "", selection = null } = {}) {
  const doc = editor.state.doc;
  const { holder, candidates } = reviewPlaces(sections, names);
  const spans = sectionSpans(doc, holder ? [holder] : candidates);
  const target =
    (holder && spans[0]) ||
    spans.find((s) => id && s.id === id) ||
    spans.find((s) => heading && s.heading.trim() === heading.trim()) ||
    (!heading && placeAt(editor.state, holder ? [holder] : candidates)) ||
    spans[0] ||
    null;
  let selected = "";
  // The LaTeX view's selection counts when its cursor is in that section.
  if (selection !== null) selected = target && target.heading.trim() === heading.trim() ? String(selection || "").trim() : "";
  else if (target) {
    const { from, to, empty } = editor.state.selection;
    if (!empty && from >= target.headingEnd && to <= target.end) selected = textWithPositions(doc, from, to).text.trim();
  }
  const intro = sections.find((s) => s.role === "introduction");
  let keywords = null;
  doc.forEach((node) => {
    if (node.type.name !== "keywords") return;
    keywords = [];
    node.forEach((child) => {
      if (child.type.name === "keyword" && !child.marks.some((m) => m.type.name === "deletion")) keywords.push(child.attrs.text);
    });
  });
  return {
    target: target
      ? {
          id: target.id || "",
          heading: target.heading,
          words: countWords(target.text),
          text: target.text.slice(0, 4000),
          allText: target.text, // how much of a written review is still there
          cited: citedIn(doc, target.headingEnd, target.end).length,
          citedKeys: citedIn(doc, target.headingEnd, target.end),
          citedElsewhere: citedElsewhere(doc, target.headingEnd, target.end),
          set: Boolean(holder),
        }
      : null,
    selection: selected,
    intro: intro ? { heading: intro.heading, words: countWords(intro.text), text: intro.text.slice(0, 8000) } : null,
    keywords, // null: the paper has no keywords field
  };
}

// Add a literature review section after the introduction (and its subsections), at the
// introduction's level, named `name`, the cursor in its empty paragraph. Its heading's
// id, or "" when the paper has no introduction.
export function addReviewSection(editor, sections, name) {
  const doc = editor.state.doc;
  const intro = sections.find((s) => s.role === "introduction");
  if (!intro) return "";
  const blocks = [];
  doc.forEach((node, pos) => blocks.push({ node, pos }));
  const heading = (b) => b.node.type.name === "heading";
  let at;
  if (!intro.heading) {
    // The text before the first heading is the introduction: the new section goes
    // before that heading.
    at = (blocks.find(heading) || blocks.find((b) => b.node.type.name === "references"))?.pos ?? doc.content.size;
  } else {
    const span = sectionSpans(doc, sections).find((s) => s.pos === intro.pos);
    at = span ? span.end : doc.content.size;
  }
  const level = intro.heading ? intro.level : 1;
  const { schema } = editor.state;
  const tr = editor.state.tr.insert(at, [schema.nodes.heading.create({ level }, schema.text(name)), schema.nodes.paragraph.create()]);
  const inside = at + 1 + name.length + 2;
  tr.setSelection(TextSelection.near(tr.doc.resolve(inside))).scrollIntoView();
  editor.view.dispatch(tr);
  editor.view.focus();
  return editor.state.doc.nodeAt(at)?.attrs.id || "";
}

// Where the review's text goes (step 9d), marked as pending `id`: "build" the text the
// author selected in the dialog, found again in the section ("replace": it becomes a
// tracked deletion, the new paragraphs after it);
// otherwise after the section's last block ("after"), or in its only, empty paragraph
// ("at"). The section's text and the place's kind, or { refused }.
export function beginReviewText(editor, sections, names, id, mode, selected) {
  const doc = editor.state.doc;
  const { holder } = reviewPlaces(sections, names);
  const span = holder && sectionSpans(doc, [holder])[0];
  if (!span) return { refused: tx("editor.review_entry.the_paper_has_no_literature") };
  const { text, positions } = textWithPositions(doc, span.headingEnd, span.end);
  if (mode === "build") {
    const at = selected ? text.indexOf(selected) : -1;
    if (at < 0) return { refused: tx("editor.review_entry.the_text_to_build_on", { heading: span.heading }) };
    const from = positions[at];
    const last = positions[at + selected.length - 1];
    if (from == null || last == null) return { refused: tx("editor.review_entry.the_text_to_build_on_2") };
    markPending(editor, id, from, last + 1);
    return { mode: "replace", text: selected, section: text };
  }
  let lastBlock = null;
  doc.forEach((node, pos) => {
    if (pos >= span.headingEnd && pos < span.end) lastBlock = { node, pos };
  });
  if (!lastBlock) {
    markPending(editor, id, span.headingEnd - 1, span.headingEnd - 1);
    return { mode: "after", text: "", section: "" };
  }
  const empty = lastBlock.node.type.name === "paragraph" && lastBlock.node.content.size === 0;
  const point = empty ? lastBlock.pos + 1 : lastBlock.pos + lastBlock.node.nodeSize - 1;
  markPending(editor, id, point, point);
  // An empty last paragraph is filled, not left as a blank line before the new text.
  return { mode: empty ? "at" : "after", text: "", section: text };
}

// Whether any of these tracked changes is still waiting (the review's text pending).
export function changesPending(doc, ids) {
  const want = new Set(ids || []);
  let found = false;
  doc.descendants((node) => {
    if (found) return false;
    if (node.marks.some((m) => (m.type.name === "insertion" || m.type.name === "deletion") && want.has(m.attrs.changeId))) found = true;
    return !found;
  });
  return found;
}
