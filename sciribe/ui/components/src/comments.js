// Comments (PLAN.md §2.4): a comment mark on the passage, and the comments' data on
// the document node, so one Undo takes back both. The cards sit in a column beside
// the page; on a narrow window they become 💬 markers that open the card on a click.
// A comment whose passage is gone entirely is not shown (and not saved): it is
// deleted with its text, as in Word, and Undo brings both back.

import { Mark } from "@tiptap/core";
import { Fragment, Slice } from "@tiptap/pm/model";
import { Plugin, PluginKey } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import { NO_TRACK } from "./track_edits.js";
import { createAnswerView } from "./ai_answer.js";
import { textWithPositions } from "./pending.js";
import { smallButton } from "./tracked_changes.js";
import { withKey } from "./cite_picker.js";
import { logEntry, OWN_LOG } from "./ref_log.js";
import { chipsCiting, withKeysRenamed, withoutKey } from "./cite_uses.js";

import { tx } from "./text.js";
// Find citations (PLAN.md §12 step 8a): where a sentence is within a range, whatever
// its spacing and the citations put in it since (a second Insert on the same sentence):
// its start and end, and where a citation goes (before its closing punctuation, after
// a citation already there); null when it is no longer there.
const escapeRe = (t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const CITES = "(?:\\s*\\\\[A-Za-z]*cite[A-Za-z]*\\*?(?:\\[[^\\]]*\\])*\\{[^}]*\\})*";
function findSentence(doc, from, to, sentence) {
  const words = sentence.trim().split(/\s+/).filter(Boolean).map((w) => {
    const [, core, end] = /^(.*?)([.!?;:,"”’)\]]*)$/s.exec(w);
    return escapeRe(core) + CITES + escapeRe(end);
  });
  if (!words.length) return null;
  const { text, positions } = textWithPositions(doc, from, to);
  const match = new RegExp(words.join("\\s+")).exec(text);
  if (!match) return null;
  const first = match.index;
  const last = first + match[0].length - 1;
  let cite = last;
  while (cite > first && /[.!?;:"”’)\]]/.test(text[cite])) cite--;
  const after = (i) => {
    const pos = positions[i];
    return pos == null ? null : pos + 1;
  };
  if (positions[first] == null || after(last) == null || after(cite) == null) return null;
  return { from: positions[first], to: after(last), cite: after(cite) };
}

// A newer Find citations run on a sentence replaces the older suggestions for it (step
// 8b): in unresolved citation comments on those sentences (`near`: the ids whose
// passage overlaps them; the same words elsewhere are another place), the lines not yet
// decided go (Inserted and Dismissed ones stay, as a record). A comment left empty is
// removed; one left with only decided papers is resolved. The comments, and the ids
// removed.
const CITE_IN = /\s*\\[A-Za-z]*cite[A-Za-z]*\*?(?:\[[^\]]*\])*\{[^}]*\}/g;
const sameText = (s) =>
  String(s || "")
    .replace(CITE_IN, "")
    .replace(/\s+([.,;:!?])/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
// A Find citations line's state (step 8c-1): "" open (Insert / Dismiss); "inserted"
// with a change id while its AI citation waits for ✓ / ✕ ("inserted" without one: put
// in as the user's own edit, before 8c-1); then "accepted", "rejected" or "dismissed".
const DONE = { inserted: tx("editor.comments.inserted"), accepted: tx("editor.comments.accepted"), rejected: tx("editor.comments.rejected"), dismissed: tx("editor.comments.dismissed"), removed: tx("editor.comments.removed"), replaced: tx("editor.comments.replaced") };
export const pending = (l) => l.kind === "cite" && l.state === "inserted" && !!l.change;
// A citation already in the sentence that doesn't support it, contradicts it or was
// retracted (step 8c-3): Remove or Dismiss; until then the comment stays.
export const PROBLEMS = new Set(["doesnt", "contradicts", "retracted"]);
export const flagged = (l) => l.kind === "cited" && PROBLEMS.has(l.verdict);
// A node's pending change of `kind` ("insertion" / "deletion"), and whether two nodes
// are in the same change (or neither is).
const changeMark = (node, kind) => node.marks.find((m) => m.type.name === kind);
const isChanged = (node, kind) => !!changeMark(node, kind);
const sameChange = (a, b) =>
  ["insertion", "deletion"].every((k) => (changeMark(a, k)?.attrs.changeId || "") === (changeMark(b, k)?.attrs.changeId || ""));
// Whether everything between `from` and `to` is pending insertion or deletion.
function onlyChangedBetween(doc, from, to) {
  let ok = true;
  doc.nodesBetween(from, to, (node, pos) => {
    if (!node.isInline || pos < from || pos >= to) return true;
    if (pos === from || pos === to) return false;
    if (!isChanged(node, "insertion") && !isChanged(node, "deletion")) ok = false;
    return false;
  });
  return ok;
}
// A line still waiting for the user: a paper to Insert or Dismiss, an AI citation's
// ✓ / ✕, a flagged citation to Remove or Dismiss.
export const undecided = (l) => (l.kind === "cite" && !l.state) || pending(l) || (flagged(l) && !l.state);
// Replace with X (step 8c-3 increment 2): the paper a flagged citation can be replaced
// with, the first suggestion for its claim still open; -1 when there is none.
export const replacementFor = (lines, line) => lines.findIndex((l) => l.kind === "cite" && !l.state && l.claim === line.claim && l.sentence === line.sentence);
// A line decided by the user (kept as a record when a newer run replaces the others).
const decidedLine = (l) => (l.kind === "cite" || flagged(l)) && !!l.state;
// Every line decided: the comment resolves itself.
export const settled = (lines) => !lines.some(undecided);

// The lines of AI citations just accepted or rejected (`accepted`, `rejected`: change
// ids), decided with them; and the references their Insert added (a copy, kept on the
// line), now rejected.
//
// A citation Inserted into the new wording of a rewrite still waiting for ✓ / ✕
// (Refine & cite, step 8c-2d: `within`, the rewrite's change id) goes with it: the
// rewrite accepted, it stays; rejected, the line is open again (Insert puts it in the
// original sentence) and the reference its Insert added goes, if nothing else cites it.
const inside = (l, ids) => l.kind === "cite" && l.state === "inserted" && l.within && ids.has(l.within);
export function decideLines(list, accepted, rejected) {
  const drop = [];
  let changed = false;
  const out = list.map((c) => {
    const touched = (l) => (pending(l) && (accepted.has(l.change) || rejected.has(l.change))) || inside(l, accepted) || inside(l, rejected);
    if (!c.citations?.some(touched)) return c;
    changed = true;
    let reopened = false;
    const citations = c.citations.map((l) => {
      if (inside(l, accepted)) {
        const { within, ...rest } = l;
        return rest;
      }
      if (inside(l, rejected)) {
        if (l.added?.id) drop.push(l.added);
        const { within, added, ...rest } = l;
        reopened = true;
        return { ...rest, state: "" };
      }
      if (!pending(l)) return l;
      if (accepted.has(l.change)) return { ...l, state: "accepted" };
      if (!rejected.has(l.change)) return l;
      if (l.added?.id) drop.push(l.added);
      return { ...l, state: "rejected" };
    });
    return { ...c, citations, resolved: reopened ? false : c.resolved || settled(citations) };
  });
  return { list: changed ? out : list, drop };
}

export function withoutOlder(list, sentences, near) {
  const asked = new Set(sentences.map(sameText));
  const removed = [];
  const out = [];
  for (const c of list) {
    if (!c.citations?.length || c.resolved || !near.has(c.id)) {
      out.push(c);
      continue;
    }
    const lines = c.citations.filter((l) => !asked.has(sameText(l.sentence)) || decidedLine(l));
    if (lines.length === c.citations.length) out.push(c);
    else if (!lines.length) removed.push(c.id);
    else {
      const open = lines.some(undecided);
      const decided = lines.some(decidedLine);
      out.push({ ...c, citations: lines, resolved: !open && decided ? true : c.resolved });
    }
  }
  return { list: out, removed };
}
// Whether a comment still has lines for a sentence (else its passage leaves it).
export const coversSentence = (c, sentence) => !!c?.citations?.some((l) => sameText(l.sentence) === sameText(sentence));

const draftKey = new PluginKey("sciribeCommentDraft");
const COLUMN = 280; // a card's width
const GAP = 16; // between the page and the column
const WIDE = 860; // narrower than this, the cards become markers

export const CommentMark = Mark.create({
  name: "comment",
  inclusive: false, // typing at its end is not part of the passage
  excludes: "", // comments may overlap
  addAttributes: () => ({
    id: {
      default: null,
      parseHTML: (el) => el.getAttribute("data-comment"),
      renderHTML: (attrs) => ({ "data-comment": attrs.id }),
    },
  }),
  parseHTML: () => [{ tag: "span[data-comment]" }],
  renderHTML: ({ HTMLAttributes }) => ["span", { ...HTMLAttributes, class: "sc-comment" }, 0],
  addProseMirrorPlugins() {
    const type = this.type;
    return [
      new Plugin({
        key: draftKey,
        // The passage of a comment being written, highlighted while the focus is in
        // its card (WebKit clears the page's selection when the focus moves).
        state: {
          init: () => null,
          apply(tr, range) {
            const meta = tr.getMeta(draftKey);
            if (meta !== undefined) return meta;
            if (!range || !tr.docChanged) return range;
            const from = tr.mapping.map(range.from, 1);
            const to = tr.mapping.map(range.to, -1);
            return from < to ? { from, to } : null;
          },
        },
        props: {
          decorations(state) {
            const range = draftKey.getState(state);
            if (!range) return null;
            return DecorationSet.create(state.doc, [Decoration.inline(range.from, range.to, { class: "sc-comment-draft" })]);
          },
          // Copied text doesn't carry its comments (or answers' passages) along.
          transformPasted: (slice, view) =>
            new Slice(stripMarks(slice.content, [type, view.state.schema.marks.answerPassage]), slice.openStart, slice.openEnd),
        },
      }),
    ];
  },
});

function stripMarks(fragment, types) {
  const nodes = [];
  fragment.forEach((node) => {
    if (node.isInline) nodes.push(node.mark(node.marks.filter((m) => !types.includes(m.type))));
    else nodes.push(node.copy(stripMarks(node.content, types)));
  });
  return Fragment.fromArray(nodes);
}

// The passage an AI tab answer is about (Explain, Ask), for *Add as comment*: an
// invisible mark, so it moves with the text and Undo brings it back with deleted
// text. Kept for the session only (Python doesn't read it).
export const AnswerPassage = Mark.create({
  name: "answerPassage",
  inclusive: false,
  excludes: "",
  addAttributes: () => ({
    id: {
      default: null,
      parseHTML: (el) => el.getAttribute("data-passage"),
      renderHTML: (attrs) => ({ "data-passage": attrs.id }),
    },
  }),
  parseHTML: () => [{ tag: "span[data-passage]" }],
  renderHTML: ({ HTMLAttributes }) => ["span", HTMLAttributes, 0],
});

function markRange(doc, name, id) {
  let range = null;
  doc.descendants((node, pos) => {
    if (!node.isInline) return true;
    if (node.marks.some((m) => m.type.name === name && m.attrs.id === id)) {
      range = range ? { from: range.from, to: pos + node.nodeSize } : { from: pos, to: pos + node.nodeSize };
    }
    return false;
  });
  return range;
}

// Where each comment's passage is: id -> {from, to}.
export function commentRanges(doc) {
  const ranges = new Map();
  doc.descendants((node, pos) => {
    if (!node.isInline) return true;
    for (const mark of node.marks) {
      if (mark.type.name !== "comment" || !mark.attrs.id) continue;
      const r = ranges.get(mark.attrs.id);
      if (!r) ranges.set(mark.attrs.id, { from: pos, to: pos + node.nodeSize });
      else {
        r.from = Math.min(r.from, pos);
        r.to = Math.max(r.to, pos + node.nodeSize);
      }
    }
    return false;
  });
  return ranges;
}

// The comments whose passage is still there, in the order of the text.
function liveComments(doc) {
  const ranges = commentRanges(doc);
  return (doc.attrs.comments || [])
    .filter((c) => ranges.has(c.id))
    .map((c) => ({ ...c, ...ranges.get(c.id) }))
    .sort((a, b) => a.from - b.from || b.to - a.to);
}

// Unresolved comments on text that is still there: the status bar's count.
export function commentCount(doc) {
  return liveComments(doc).filter((c) => !c.resolved).length;
}

const PART_NAMES = ["title", "abstract", "keywords"];
function partAt(doc, pos) {
  const $pos = doc.resolve(pos);
  const top = $pos.depth >= 1 ? $pos.node(1).type.name : null;
  return PART_NAMES.includes(top) || top === "authors" ? top : "body";
}

const WORD = /[\p{L}\p{N}_'’-]/u;
const CHIP = "￼"; // a keyword chip (or another inline leaf) in a block's text

// What a new comment goes on (PLAN.md §2.4): the selection, in one part of the paper;
// without one, the word at the cursor, or the word just before it. {from, to} or
// {reason}.
export function commentTarget(state) {
  const { from, to, empty, $from } = state.selection;
  const NONE = { reason: tx("editor.comments.select_text_or_place_the") };
  if (!empty) {
    if (partAt(state.doc, from) !== partAt(state.doc, Math.max(from, to - 1))) {
      return { reason: tx("editor.comments.a_comment_stays_in_one") };
    }
    if (partAt(state.doc, from) === "authors") return { reason: tx("editor.comments.the_authors_can_t_be") };
    if (!state.doc.textBetween(from, to, " ", CHIP).trim()) return NONE;
    return { from, to };
  }
  const parent = $from.parent;
  if (!parent.isTextblock) return NONE;
  const text = parent.textBetween(0, parent.content.size, null, CHIP);
  const isWord = (ch) => !!ch && (WORD.test(ch) || (ch === CHIP && parent.type.name === "keywords"));
  let at = $from.parentOffset;
  if (!isWord(text[at]) && !isWord(text[at - 1])) {
    while (at > 0 && !isWord(text[at - 1])) at--; // the word just before
    if (at === 0) return NONE;
  }
  if (text[at - 1] === CHIP || (text[at] === CHIP && !isWord(text[at - 1]))) {
    const start = text[at - 1] === CHIP ? at - 1 : at;
    return { from: $from.start() + start, to: $from.start() + start + 1 };
  }
  let start = at;
  let end = at;
  while (start > 0 && isWord(text[start - 1]) && text[start - 1] !== CHIP) start--;
  while (end < text.length && isWord(text[end]) && text[end] !== CHIP) end++;
  if (start === end) return NONE;
  return { from: $from.start() + start, to: $from.start() + end };
}

export const newId = () => "c" + Math.random().toString(36).slice(2, 10);
export const now = () => new Date().toISOString().replace(/\.\d+Z$/, "Z");

function setComments(tr, list) {
  return tr.setDocAttribute("comments", list).setMeta(NO_TRACK, true);
}

function initials(name) {
  const parts = String(name || "?").trim().split(/\s+/);
  return (parts.length > 1 ? parts[0][0] + parts.at(-1)[0] : parts[0].slice(0, 2)).toUpperCase();
}

// "10:02" today, else "14 Dec"; the full date and time on hover.
function when(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return { short: "", full: "" };
  const today = new Date().toDateString() === date.toDateString();
  const locale = tx("dates.locale"); // the interface's language, not the system's
  const short = today
    ? date.toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit" })
    : date.toLocaleDateString(locale, { day: "numeric", month: "short" });
  return { short, full: date.toLocaleString(locale) };
}

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

function linkButton(label, onPress, cls = "") {
  const b = el("button", `sc-cmt-btn ${cls}`.trim(), label);
  b.type = "button";
  b.addEventListener("click", (event) => {
    event.stopPropagation();
    onPress();
  });
  return b;
}

// A text box with Cancel and a main button; ⌘/Ctrl+Enter presses it, Esc cancels.
function textBox(placeholder, value, okLabel, onOk, onCancel) {
  const box = el("div", "sc-cmt-box");
  const area = el("textarea", "sc-cmt-input");
  area.placeholder = placeholder;
  area.value = value || "";
  area.rows = 2;
  const ok = linkButton(okLabel, () => area.value.trim() && onOk(area.value.trim()), "sc-cmt-ok");
  const sync = () => {
    ok.disabled = !area.value.trim();
    area.style.height = "auto";
    area.style.height = `${area.scrollHeight}px`;
  };
  area.addEventListener("input", sync);
  area.addEventListener("keydown", (event) => {
    event.stopPropagation(); // the page's shortcuts don't act on the card's text
    if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      if (area.value.trim()) onOk(area.value.trim());
    } else if (event.key === "Escape") {
      event.preventDefault();
      onCancel();
    }
  });
  const row = el("div", "sc-cmt-row");
  row.append(linkButton(tx("common.cancel"), onCancel), ok);
  box.append(area, row);
  sync();
  box.focusNow = () => {
    area.focus();
    sync();
  };
  return box;
}

// The column of cards beside a view's text, for either view (PLAN.md §2.4; the LaTeX
// view's since step 8a-2). `store` is shared by both views: the user's name and what is
// shown. `surface` says where the comments are and changes their data:
//   live()      the comments whose passage is there, with {from, to}, in text order
//   list()      every comment's data;  setList(list) changes it
//   remove(id)  a comment and its passage's marks taken away
//   top(pos)    a place's height in the host;  right() the text's right edge in it
//   draft()     the passage of a comment being written ({from, to}) or null
//   post(text), cancel(), focus(), onRender(live)
//   room()      the width the text and the cards may share (else the host's)
// `scope` is the CSS selector of the text, for the passages' yellow.
export function createCommentColumn(host, store, surface, { scope, onCite, onOpenDoi, onRemove, onReplace }) {
  const column = el("div", "sc-comments");
  column.setAttribute("aria-label", tx("editor.comments.comments"));
  host.appendChild(column);
  // Clicks in the column are the cards' own (the LaTeX view's text is around it).
  column.addEventListener("mousedown", (event) => event.stopPropagation());
  const style = el("style");
  document.head.appendChild(style);
  const cards = new Map(); // id -> card element ("draft" for the one being written)
  let active = null;
  let frame = 0;

  const schedule = () => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(render);
  };
  const comments = () => surface.list();
  // A change to a comment's data; its card is drawn again (closing a reply or edit box).
  const update = (id, change) => {
    cards.get(id)?.remove();
    cards.delete(id);
    surface.setList(comments().map((c) => (c.id === id ? change(c) : c)));
    schedule();
  };

  function remove(id) {
    if (active === id) active = null;
    surface.remove(id);
    schedule();
    surface.focus();
  }

  function dropDraft() {
    cards.get("draft")?.remove();
    cards.delete("draft");
  }

  function head(author, time) {
    const row = el("div", "sc-cmt-head");
    const ai = author === "AI";
    const who = el("span", ai ? "sc-cmt-who sc-cmt-ai" : "sc-cmt-who", ai ? "AI" : initials(author));
    const name = el("span", "sc-cmt-name", ai ? "" : author); // the tag says AI
    if (ai) who.title = tx("editor.comments.written_by_the_ai");
    const t = when(time);
    const stamp = el("span", "sc-cmt-time", t.short);
    stamp.title = t.full;
    row.append(who, name, stamp);
    return row;
  }

  function draftCard() {
    const card = el("div", "sc-cmt-card sc-cmt-active");
    card.dataset.key = "draft";
    card.append(head(store.me, now()), textBox(tx("editor.comments.add_a_comment"), "", tx("editor.comments.post"), (text) => surface.post(text), () => surface.cancel()));
    return card;
  }

  // A comment's card: its text, the replies, then (when active) what can be done.
  function commentCard(c) {
    const card = el("div", "sc-cmt-card");
    card.dataset.key = c.id;
    card.dataset.data = JSON.stringify(c);
    if (c.resolved) card.classList.add("sc-cmt-resolved");
    card.append(head(c.author, c.time));
    const mine = c.author === store.me && store.me;
    if (c.question) card.append(el("div", "sc-cmt-question", tx("editor.comments.asked", { question: c.question })));
    if (c.citations?.length) card.append(citationList(c));
    else if (c.author === "AI") {
      // The AI's text as in the AI tab: Markdown, with maths typeset.
      const body = el("div", "sc-cmt-text sc-cmt-md");
      createAnswerView(body).setText(c.text);
      card.append(body);
    } else card.append(el("div", "sc-cmt-text", c.text));
    for (const r of c.replies || []) {
      const reply = el("div", "sc-cmt-reply");
      reply.append(head(r.author, r.time), el("div", "sc-cmt-text", r.text));
      if (r.author === store.me && store.me) {
        reply.append(
          linkButton(tx("common.delete"), () => update(c.id, (x) => ({ ...x, replies: x.replies.filter((y) => y.id !== r.id) })), "sc-cmt-quiet"),
        );
      }
      card.append(reply);
    }
    if (c.resolved) card.append(el("div", "sc-cmt-state", tx("editor.comments.resolved")));
    const actions = el("div", "sc-cmt-actions");
    const openBox = (box) => {
      actions.replaceWith(box);
      box.focusNow();
    };
    if (c.resolved) {
      actions.append(linkButton(tx("editor.comments.reopen"), () => update(c.id, (x) => ({ ...x, resolved: false }))));
    } else {
      actions.append(
        linkButton(tx("editor.comments.reply"), () =>
          openBox(
            textBox(
              tx("editor.comments.reply_2"),
              "",
              tx("editor.comments.reply"),
              (text) => update(c.id, (x) => ({ ...x, replies: [...(x.replies || []), { id: "r" + newId().slice(1), author: store.me, time: now(), text }] })),
              () => rebuild(c.id),
            ),
          ),
        ),
        linkButton(tx("editor.comments.resolve"), () => {
          active = null;
          update(c.id, (x) => ({ ...x, resolved: true }));
        }),
      );
    }
    if (c.author === "AI" && !mine) actions.append(linkButton(tx("common.delete"), () => remove(c.id), "sc-cmt-quiet"));
    if (mine) {
      actions.append(
        linkButton(tx("editor.comments.edit"), () => {
          const text = card.querySelector(":scope > .sc-cmt-text");
          const box = textBox("", c.text, tx("common.save"), (value) => update(c.id, (x) => ({ ...x, text: value })), () => rebuild(c.id));
          text.replaceWith(box);
          actions.remove();
          box.focusNow();
        }),
        linkButton(tx("common.delete"), () => remove(c.id), "sc-cmt-quiet"),
      );
    }
    card.append(actions);
    card.addEventListener("mousedown", (event) => {
      if (event.target.closest("button, textarea")) return;
      event.preventDefault(); // the page keeps its focus and selection
      activate(c.id);
    });
    return card;
  }

  // Find citations' comment (step 8a): each claim of the paragraph with its papers,
  // Insert / Dismiss on each; contradicting papers and claims without one, in words.
  // The citations already in a sentence come first (step 8c-3), under *Already cited*,
  // then the papers suggested, under *Suggested*.
  function citationList(c) {
    const list = el("div", "sc-cmt-cites");
    let claim = null;
    let cited = false;
    c.citations.forEach((line, i) => {
      if (line.claim !== claim) {
        claim = line.claim;
        cited = false;
        list.append(el("div", "sc-cmt-claim", `“${line.claim}”`));
      }
      if (line.kind === "cited") {
        if (!cited) list.append(el("div", "sc-cmt-part", tx("editor.comments.already_cited")));
        cited = true;
        list.append(checkedRow(line, c, i));
        return;
      }
      if (cited) {
        list.append(el("div", "sc-cmt-part", tx("editor.comments.suggested")));
        cited = false;
      }
      const row = el("div", "sc-cmt-cite");
      const tags = el("div", "sc-cmt-tags");
      const tag = (text, bad) => tags.append(el("span", bad ? "sc-cmt-tag bad" : "sc-cmt-tag", text));
      if (line.kind === "nomatch") {
        tag(tx("editor.comments.no_match"));
        row.append(tags, el("div", "sc-cmt-cite-why", line.reason || ""));
        list.append(row);
        return;
      }
      // A paper suggested for an earlier claim, fitting this one too (step 8b).
      if (line.kind === "same") {
        row.append(el("div", "sc-cmt-cite-why", line.reason || ""));
        list.append(row);
        return;
      }
      if (line.kind === "contradicts") tag(tx("editor.comments.contradicts"), true);
      if (line.uncertain) tag(tx("editor.comments.uncertain"));
      if (tags.childNodes.length) row.append(tags);
      row.append(el("div", "sc-cmt-cite-paper", [line.who, line.title].filter(Boolean).join(" — ")));
      const doi = String(line.item?.DOI || "");
      if (doi) {
        const link = linkButton(doi, () => onOpenDoi?.(doi), "sc-cmt-doi");
        link.title = tx("editor.comments.open_in_your_web_browser");
        row.append(link);
      }
      if (line.reason) row.append(el("div", "sc-cmt-cite-why", line.reason));
      if (line.signals) row.append(el("div", "sc-cmt-cite-meta", line.signals));
      if (line.also?.length) row.append(el("div", "sc-cmt-cite-meta", tx(line.kind === "contradicts" ? "editor.comments.also_contradicts" : "editor.comments.also_fits", { titles: line.also.map((a) => `“${a}”`).join("; ") })));
      if (line.kind === "cite") {
        const actions = el("div", "sc-cmt-cite-actions");
        if (pending(line)) {
          // An AI citation waiting for a decision (step 8c-1): the same ✓ / ✕ as the
          // citation's own in the text.
          actions.append(
            el("span", "sc-cmt-cite-done", tx("editor.comments.inserted")),
            smallButton("icon:checkmark", "sc-ok", tx("editor.comments.accept_the_citation"), () => surface.decideChange?.(line.change, true)),
            smallButton("icon:dismiss", "sc-no", tx("editor.comments.reject_the_citation"), () => surface.decideChange?.(line.change, false)),
          );
        } else if (line.state) actions.append(el("span", "sc-cmt-cite-done", DONE[line.state] || tx("editor.comments.inserted")));
        else if (!c.resolved) {
          actions.append(
            linkButton(tx("common.insert"), () => onCite?.(c.id, i)),
            linkButton(tx("editor.comments.dismiss"), () => decide(c.id, i, "dismissed"), "sc-cmt-quiet"),
          );
        }
        row.append(actions);
      }
      list.append(row);
    });
    // Insert all and Dismiss all (step 8b): every paper still open, when there is more
    // than one. Dismiss all is one step for Undo.
    const open = c.citations.filter((l) => l.kind === "cite" && !l.state).length;
    if (open > 1 && !c.resolved) {
      const all = el("div", "sc-cmt-cite-all");
      all.append(
        linkButton(tx("editor.comments.insert_all"), () => onCite?.(c.id, "all")),
        linkButton(tx("editor.comments.dismiss_all"), () => dismissAll(c.id), "sc-cmt-quiet"),
      );
      list.append(all);
    }
    return list;
  }

  // A citation already there, checked (step 8c-3): one quiet line when it supports,
  // is cited as a contrast, couldn't be checked or isn't in the references; a tag and
  // the reason when it doesn't support the sentence, contradicts it or was retracted.
  const PROBLEM = { doesnt: tx("editor.comments.doesn_t_support_this"), contradicts: tx("editor.comments.contradicts_this"), retracted: tx("editor.comments.retracted") };
  const QUIET = {
    supports: (l) => tx("editor.comments.supports_it", { who: l.who }),
    contrast: (l) => tx("editor.comments.cited_as_a_contrast_left", { who: l.who }),
    nocheck: (l) => `${l.who} — couldn't check: ${(l.reason || "no abstract").replace(/\.$/, "").replace(/^./, (ch) => ch.toLowerCase())}`,
    missing: (l) => tx("editor.comments.not_in_the_references", { key: l.key }),
  };
  function checkedRow(line, c, i) {
    const row = el("div", "sc-cmt-cite");
    if (!PROBLEM[line.verdict]) {
      row.classList.add("sc-cmt-quiet-line");
      row.append(el("div", "sc-cmt-cite-meta", (QUIET[line.verdict] || QUIET.nocheck)(line)));
      return row;
    }
    const tags = el("div", "sc-cmt-tags");
    tags.append(el("span", "sc-cmt-tag bad", PROBLEM[line.verdict]));
    row.append(tags, el("div", "sc-cmt-cite-paper", [line.who, line.title].filter(Boolean).join(" — ")));
    if (line.reason && line.verdict !== "retracted") row.append(el("div", "sc-cmt-cite-why", line.reason));
    if (line.verdict !== "retracted") row.append(el("div", "sc-cmt-cite-meta", tx("editor.comments.judged_from_the_abstract")));
    const actions = el("div", "sc-cmt-cite-actions");
    if (line.state === "replaced") actions.append(el("span", "sc-cmt-cite-done", tx("editor.comments.replaced_by", { value: line.replacedBy || line.key })));
    else if (line.state) actions.append(el("span", "sc-cmt-cite-done", DONE[line.state] || line.state));
    else if (!c.resolved) {
      const j = replacementFor(c.citations, line);
      if (j >= 0) {
        const replace = linkButton(tx("editor.comments.replace_with", { value: c.citations[j].who }), () => onReplace?.(c.id, i, j));
        replace.title = tx("editor.comments.cite_here_instead_of_the", { value: c.citations[j].who, key: line.key });
        actions.append(replace);
      }
      const remove = linkButton(tx("common.remove"), () => onRemove?.(c.id, i));
      remove.title = tx("editor.comments.take_out_of_this_sentence", { key: line.key });
      actions.append(remove, linkButton(tx("editor.comments.dismiss"), () => decide(c.id, i, "dismissed"), "sc-cmt-quiet"));
    }
    row.append(actions);
    return row;
  }

  function dismissAll(id) {
    update(id, (x) => {
      const citations = x.citations.map((l) => (l.kind === "cite" && !l.state ? { ...l, state: "dismissed" } : l));
      return { ...x, citations, resolved: x.resolved || settled(citations) };
    });
  }

  // A citation line decided; the comment resolves itself when none is left open.
  function decide(id, index, state, key = "") {
    update(id, (x) => {
      const citations = x.citations.map((l, j) => (j === index ? { ...l, state, key: key || l.key || "" } : l));
      return { ...x, citations, resolved: x.resolved || settled(citations) };
    });
  }

  function rebuild(id) {
    cards.get(id)?.remove();
    cards.delete(id);
    schedule();
  }

  function activate(id) {
    if (active === "draft") return;
    active = id;
    schedule();
  }

  // The innermost comment among those at the cursor (`here`, their ids) becomes the
  // active one; none closes the card. Not in the narrow layout: there a card opens
  // only from its 💬 icon, so clicking commented text doesn't cover it (the user,
  // 2026-12-20).
  let narrow = false;
  function follow(here) {
    if (active === "draft" || narrow) return;
    let best = null;
    for (const c of surface.live()) {
      if (c.resolved && !store.showResolved) continue;
      if (here.has(c.id) && (!best || c.to - c.from < best.to - best.from)) best = c;
    }
    const id = best?.id ?? null;
    if (id !== active) {
      active = id;
      schedule();
    }
  }

  function render() {
    const live = surface.live();
    surface.onRender?.(live);
    const draft = surface.draft();
    const shown = store.show ? live.filter((c) => !c.resolved || store.showResolved) : [];
    const items = shown.map((c) => ({ key: c.id, from: c.from, data: c }));
    if (draft) items.push({ key: "draft", from: draft.from });
    items.sort((a, b) => a.from - b.from);
    if (active && !items.some((i) => i.key === active)) active = null;

    // Highlights: pale yellow, stronger for the active comment; none when hidden.
    style.textContent = shown
      .map((c) => `${scope} [data-comment="${CSS.escape(c.id)}"]{background-color:${c.id === active ? "rgba(250,200,40,.5)" : "rgba(250,210,60,.26)"}}`)
      .join("\n");

    const wide = (surface.room?.() ?? host.clientWidth) >= WIDE;
    narrow = !wide;
    host.classList.toggle("sc-with-comments", items.length > 0 && wide);
    column.classList.toggle("sc-comments-narrow", !wide);
    column.hidden = !items.length;
    // Cards: kept while their data is the same, so text being typed in one stays.
    const keys = new Set(items.map((i) => i.key));
    for (const [key, card] of cards) {
      if (!keys.has(key)) {
        card.remove();
        cards.delete(key);
      }
    }
    for (const item of items) {
      let card = cards.get(item.key);
      // Drawn again when its data changed, unless a box in it is being typed in.
      const typing = card?.contains(document.activeElement) && /^(TEXTAREA|INPUT)$/.test(document.activeElement.tagName);
      if (item.data && card && card.dataset.data !== JSON.stringify(item.data) && !typing) {
        card.remove();
        card = null;
      }
      if (!card) {
        card = item.data ? commentCard(item.data) : draftCard();
        cards.set(item.key, card);
        column.appendChild(card);
      }
      card.classList.toggle("sc-cmt-active", item.key === active);
      item.card = card;
    }
    for (const marker of column.querySelectorAll(".sc-cmt-marker")) marker.remove();

    const left = surface.right();
    if (wide) {
      column.style.left = `${left + GAP}px`;
      for (const item of items) {
        item.card.hidden = false;
        item.card.style.left = "";
      }
      // Each card level with its passage; the active one exactly there, the others
      // moved up or down to make room, as in Word.
      for (const item of items) {
        item.top = surface.top(item.from);
        item.height = item.card.offsetHeight;
      }
      const pivot = Math.max(0, items.findIndex((i) => i.key === active));
      let y = -Infinity;
      for (let i = pivot; i < items.length; i++) {
        items[i].y = Math.max(items[i].top, y);
        y = items[i].y + items[i].height + 8;
      }
      y = items[pivot]?.y ?? 0;
      for (let i = pivot - 1; i >= 0; i--) {
        items[i].y = Math.min(items[i].top, y - items[i].height - 8);
        y = items[i].y;
      }
      for (const item of items) item.card.style.top = `${item.y}px`;
    } else {
      // Narrow: a 💬 marker at the text's right edge for each; the active card opens
      // below its marker, over the text.
      column.style.left = "0px";
      const perLine = new Map();
      for (const item of items) {
        const top = surface.top(item.from);
        const n = perLine.get(Math.round(top)) || 0;
        perLine.set(Math.round(top), n + 1);
        if (item.key !== "draft") {
          const marker = el("button", "sc-cmt-marker");
          marker.type = "button";
          marker.textContent = "💬";
          marker.title = tx("editor.comments.comment_by", { author: item.data.author });
          marker.setAttribute("aria-label", marker.title);
          marker.style.left = `${left - 30 - n * 22}px`;
          marker.style.top = `${top}px`;
          marker.addEventListener("mousedown", (event) => {
            event.preventDefault();
            event.stopPropagation();
            active = active === item.key ? null : item.key;
            schedule();
          });
          column.appendChild(marker);
        }
        item.card.hidden = item.key !== active;
        if (!item.card.hidden) {
          item.card.style.top = `${top + 28}px`;
          item.card.style.left = `${Math.max(8, left - COLUMN - 8)}px`;
        }
      }
    }
    if (!wide) for (const item of items) if (item.card.hidden) item.card.style.left = "";
  }

  // A click anywhere but on a card or commented text (the space below the text, the
  // page's margins, outside the editor) closes the open card; a click in commented
  // text makes that comment's card the active one through the cursor (follow), in the
  // wide layout only.
  const onDocDown = (event) => {
    if (active === null || active === "draft") return;
    const target = event.target instanceof Element ? event.target : event.target?.parentElement;
    if (!target || column.contains(target) || target.closest(`${scope} [data-comment]`)) return;
    active = null;
    schedule();
  };
  document.addEventListener("mousedown", onDocDown, true);
  const resize = new ResizeObserver(schedule);
  resize.observe(host);
  window.addEventListener("resize", schedule);
  schedule();

  return {
    schedule,
    render,
    follow,
    decide,
    activate,
    get active() {
      return active;
    },
    set active(id) {
      active = id;
    },
    dropDraft,
    draftBox: () => cards.get("draft")?.querySelector("textarea"),
    // The box of the card being written focused; a menu closing just after (Review →
    // New comment) gives the focus back to its button, so for a moment the box takes
    // it back from a button or menu.
    focusDraft() {
      const box = cards.get("draft")?.querySelector("textarea");
      if (!box) return;
      box.focus();
      const until = Date.now() + 1000;
      const keep = (event) => {
        if (Date.now() > until || !box.isConnected) return document.removeEventListener("focusin", keep, true);
        if (event.target instanceof Element && event.target.closest("button, .q-menu")) setTimeout(() => box.isConnected && box.focus());
      };
      document.addEventListener("focusin", keep, true);
    },
    // The user's name changed: every card is drawn again (what is theirs to edit).
    redraw() {
      for (const card of [...cards.values()]) if (card.dataset.key !== "draft") card.remove();
      for (const key of [...cards.keys()]) if (key !== "draft") cards.delete(key);
      schedule();
    },
    destroy() {
      cancelAnimationFrame(frame);
      document.removeEventListener("mousedown", onDocDown, true);
      resize.disconnect();
      window.removeEventListener("resize", schedule);
      column.remove();
      style.remove();
    },
  };
}

// The Word view's comments: marks on the text, their data on the document node.
export function createComments(editor, host, onPassages, onCite, onOpenDoi, store = { me: "", show: true, showResolved: false }, onRemove = null, onReplace = null) {
  // The AI tab's answers: passage id -> the comment made from it (or null), and the
  // state last told to Python: "added", "ready" or "gone".
  const answers = new Map();
  const told = new Map();

  const comments = () => editor.state.doc.attrs.comments || [];
  const page = () => editor.view.dom;

  // Each answer's Add as comment: "added" while its comment is there, "ready" while its
  // passage is, else "gone"; Python hears of changes only.
  function tellPassages(live) {
    if (!answers.size) return;
    const doc = editor.state.doc;
    const ids = new Set(live.map((c) => c.id));
    const changed = {};
    for (const [id, commentId] of answers) {
      const state = commentId && ids.has(commentId) ? "added" : markRange(doc, "answerPassage", id) ? "ready" : "gone";
      if (told.get(id) !== state) changed[id] = told.set(id, state).get(id);
    }
    if (Object.keys(changed).length) onPassages?.(changed);
  }

  const surface = {
    decideChange: (change, accept) => (accept ? editor.commands.acceptChange(change) : editor.commands.rejectChange(change)),
    live: () => liveComments(editor.state.doc),
    list: comments,
    setList: (list) => editor.view.dispatch(setComments(editor.state.tr, list)),
    remove(id) {
      const tr = editor.state.tr;
      tr.removeMark(0, tr.doc.content.size, editor.schema.marks.comment.create({ id }));
      editor.view.dispatch(setComments(tr, comments().filter((c) => c.id !== id)));
    },
    top(pos) {
      try {
        return editor.view.coordsAtPos(pos).top - host.getBoundingClientRect().top;
      } catch {
        return 0;
      }
    },
    right: () => page().offsetLeft + page().offsetWidth,
    draft: () => draftKey.getState(editor.state),
    post(text) {
      const range = draftKey.getState(editor.state);
      if (!range) return surface.cancel();
      const id = newId();
      const tr = editor.state.tr;
      tr.addMark(range.from, range.to, editor.schema.marks.comment.create({ id }));
      setComments(tr, [...comments(), { id, author: store.me, time: now(), text, resolved: false, replies: [] }]);
      tr.setMeta(draftKey, null);
      cards.active = id;
      cards.dropDraft();
      editor.view.dispatch(tr);
      editor.commands.focus();
    },
    cancel() {
      if (draftKey.getState(editor.state)) editor.view.dispatch(editor.state.tr.setMeta(draftKey, null).setMeta("addToHistory", false));
      cards.dropDraft();
      cards.schedule();
      editor.commands.focus();
    },
    focus: () => editor.commands.focus(),
    onRender: tellPassages,
  };
  const cards = createCommentColumn(host, store, surface, {
    scope: ".sc-word-page",
    onCite,
    onOpenDoi,
    onRemove,
    onReplace,
  });

  // New comment: "" when started; else why not ("name": the user's name is needed first).
  function start() {
    const target = commentTarget(editor.state);
    if (target.reason) return target.reason;
    if (!store.me) return "name";
    cards.dropDraft();
    store.show = true;
    cards.active = "draft";
    editor.view.dispatch(editor.state.tr.setMeta(draftKey, { from: target.from, to: target.to }).setMeta("addToHistory", false));
    cards.render();
    cards.focusDraft();
    return "";
  }

  // Find citations' results: one comment per paragraph, on its claims' sentences.
  // The ids of the comments added ([] when the passage is gone).
  function addCitations(passageId, groups) {
    const range = markRange(editor.state.doc, "answerPassage", passageId);
    if (!range) return [];
    const tr = editor.state.tr;
    const doc = tr.doc;
    const mark = (id) => editor.schema.marks.comment.create({ id });
    // Where each sentence is, and the comments already on it.
    const found = groups.map((g) => g.sentences.map((s) => ({ sentence: s, at: findSentence(doc, range.from, range.to, s) })).filter((x) => x.at));
    const near = new Set();
    for (const { at } of found.flat()) {
      doc.nodesBetween(at.from, at.to, (node) => {
        for (const m of node.marks) if (m.type.name === "comment") near.add(m.attrs.id);
      });
    }
    const older = withoutOlder(comments(), groups.flatMap((g) => g.sentences), near);
    const list = [...older.list];
    const added = [];
    groups.forEach((group, n) => {
      if (!found[n].length) return;
      const id = newId();
      for (const { at } of found[n]) tr.addMark(at.from, at.to, mark(id));
      list.push({ id, author: "AI", time: now(), text: group.text, resolved: false, replies: [], citations: group.lines });
      added.push(id);
    });
    if (!added.length) return [];
    for (const id of older.removed) tr.removeMark(0, tr.doc.content.size, mark(id));
    // An older comment kept for other sentences leaves these ones.
    for (const { sentence, at } of found.flat()) {
      for (const c of older.list) if (near.has(c.id) && c.citations?.length && !c.resolved && !coversSentence(c, sentence)) tr.removeMark(at.from, at.to, mark(c.id));
    }
    setComments(tr, list);
    store.show = true;
    cards.active = added[0];
    editor.view.dispatch(tr);
    return added;
  }

  // Insert: the citation at the end of its sentence (merged with one already there),
  // tracked like any edit of the author's; false when the sentence is gone.
  // Insert: the citation at the end of its sentence, joined to one already there, as the
  // user's own edit (tracked when Track changes is on): the user chose it. `ops`: the
  // reference added for it (ref_log.js), logged in the same step, so one Undo takes
  // back both (step 8c-1).
  function citeAt(id, index, key, ops = null) {
    const line = comments().find((x) => x.id === id)?.citations?.[index];
    const range = markRange(editor.state.doc, "comment", id);
    if (!line || !range) return false;
    // Refine & cite's line (step 8c-2d): in the new wording while it is there (the
    // rewrite waiting or accepted), else in the original sentence (it was rejected).
    const doc = editor.state.doc;
    // The sentence matched without its citations: any there now (an Insert before this
    // one joined to a citation it had) are allowed after any word.
    const bare = (t) => t.replace(CITE_IN, "");
    const at = (line.revised && findSentence(doc, range.from, range.to, bare(line.revised))) || findSentence(doc, range.from, range.to, bare(line.sentence));
    if (!at) return false;
    const { schema } = editor.state;
    const tr = editor.state.tr;
    const before = tr.doc.resolve(at.cite).nodeBefore;
    // In the AI's new wording, still waiting for ✓ / ✕: the citation is part of that
    // change, so it goes if the rewrite is rejected.
    const aiIns = before?.marks.find((m) => m.type.name === "insertion" && m.attrs.author === "AI");
    const joined = before?.type.name === "latexInline" && !before.marks.some((m) => m.type.name === "deletion") ? withKey(before.attrs.source, key) : null;
    if (joined) {
      if (joined !== before.attrs.source) {
        const node = before.type.create({ ...before.attrs, source: joined }, null, aiIns ? before.marks : before.marks.filter((m) => m.type.name !== "insertion"));
        tr.replaceWith(at.cite - before.nodeSize, at.cite, node);
      }
    } else {
      // Inside the comment's highlight (and the rewrite's change).
      const marks = (before?.marks || []).filter((m) => m.type.name === "comment" || m === aiIns);
      const chip = schema.nodes.latexInline.create({ source: `\\cite{${key}}` }, null, marks);
      const space = before?.isText && !/\s$/.test(before.text);
      tr.insert(at.cite, space ? [schema.text(" ", marks), chip] : [chip]);
    }
    if (aiIns) tr.setMeta(NO_TRACK, true);
    const ref = ops?.find((o) => !o.before && o.after)?.after;
    const extra = aiIns ? { within: aiIns.attrs.changeId, ...(ref ? { added: ref } : {}) } : {};
    const list = comments().map((c) => {
      if (c.id !== id) return c;
      const citations = c.citations.map((l, j) => (j === index ? { ...l, state: "inserted", key, ...extra } : l));
      return { ...c, citations, resolved: c.resolved || settled(citations) };
    });
    tr.setDocAttribute("comments", list);
    if (ops?.length) tr.setMeta(OWN_LOG, true).setDocAttribute("referenceLog", [...(tr.doc.attrs.referenceLog || []), logEntry(ops)]);
    editor.view.dispatch(tr);
    return true;
  }

  // A flagged citation's chips: those in its sentence; when the sentence isn't to be
  // found as it was (Refine & cite's rewrite waiting for ✓ / ✕), the one chip citing
  // its key in the comment's passage, if there is only one. With a rewrite waiting, a
  // copy of it in the old wording (pending deletion) goes too: only changed text lies
  // between the two, so rejecting the rewrite doesn't bring the key back.
  function flaggedChips(doc, range, line) {
    const inside = ({ pos }) => pos >= range.from && pos < range.to;
    const all = chipsCiting(doc, line.key).filter(inside);
    const at = findSentence(doc, range.from, range.to, line.sentence.replace(CITE_IN, ""));
    const chosen = at ? all.filter(({ pos }) => pos >= at.from && pos < at.to) : all.length === 1 ? all : [];
    const old = chipsCiting(doc, line.key, true).filter((c) => inside(c) && isChanged(c.node, "deletion") && !chosen.some((x) => x.pos === c.pos));
    const twins = old.filter((o) => chosen.some((c) => onlyChangedBetween(doc, Math.min(o.pos, c.pos), Math.max(o.pos, c.pos))));
    return [...chosen, ...twins].sort((a, b) => a.pos - b.pos);
  }

  // Each chip's new source (`edit`: "" deletes it, with the space before it when that
  // space is marked as the chip is), its marks kept; then the copies in the old and new
  // wording made one where they now match (tidyCopies). Not tracked as the user's edit when any of them is
  // part of a pending change (the change itself is edited, as Insert does, step 8c-2d).
  function editChips(tr, chips, edit) {
    const { schema } = editor.state;
    const changed = (n) => isChanged(n, "insertion") || isChanged(n, "deletion");
    for (const { pos, node } of [...chips].sort((a, b) => b.pos - a.pos)) {
      const source = edit(node.attrs.source);
      if (source === node.attrs.source) continue;
      if (source) {
        tr.replaceWith(pos, pos + node.nodeSize, schema.nodes.latexInline.create({ ...node.attrs, source }, null, node.marks));
        continue;
      }
      const before = tr.doc.resolve(pos).nodeBefore;
      const space = before?.isText && /[ \u00a0]$/.test(before.text) && sameChange(before, node) ? 1 : 0;
      tr.delete(pos - space, pos + node.nodeSize);
    }
    tidyCopies(tr, chips.map((c) => tr.mapping.map(c.pos, 1)));
    if (chips.some(({ node }) => changed(node))) tr.setMeta(NO_TRACK, true);
  }

  // A rewrite waiting whose old and new wording around `positions` both end (or both
  // start) with the same citation: the two copies become one, outside the change (the
  // new one unmarked and the old one dropped at the end; the old one unmarked and the
  // new one dropped at the start), so either decision gives the same text as before
  // and the citation isn't shown as changed.
  function tidyCopies(tr, positions) {
    const { schema } = editor.state;
    const changed = (n) => isChanged(n, "insertion") || isChanged(n, "deletion");
    const chip = (n) => n.type.name === "latexInline";
    const ops = new Map(); // pos -> { node, drop } (drop, or unmark)
    const done = new Set();
    for (const at of positions) {
      if (at > tr.doc.content.size) continue;
      const $at = tr.doc.resolve(at);
      const parent = $at.parent;
      if (!parent.isTextblock) continue;
      const kids = [];
      parent.forEach((node, offset) => kids.push({ node, pos: $at.start() + offset }));
      let i = kids.findIndex((k) => k.pos <= at && at < k.pos + k.node.nodeSize);
      if (i < 0) i = kids.findIndex((k) => k.pos >= at);
      if (i < 0 || !changed(kids[i].node)) continue;
      let l = i;
      let r = i;
      while (l > 0 && changed(kids[l - 1].node)) l--;
      while (r < kids.length - 1 && changed(kids[r + 1].node)) r++;
      if (done.has(kids[l].pos)) continue;
      done.add(kids[l].pos);
      const region = kids.slice(l, r + 1);
      const kindOf = (n) => (isChanged(n, "deletion") ? "deletion" : "insertion");
      const pair = (end, others) => {
        if (!chip(end.node)) return null;
        const twin = others.find((k) => kindOf(k.node) !== kindOf(end.node));
        return twin && chip(twin.node) && twin.node.attrs.source === end.node.attrs.source ? twin : null;
      };
      const last = region.at(-1);
      const lastTwin = pair(last, [...region].reverse());
      if (lastTwin) {
        ops.set(last.pos, { node: last.node, drop: false });
        ops.set(lastTwin.pos, { node: lastTwin.node, drop: true });
      }
      const first = region[0];
      const firstTwin = pair(first, region);
      if (firstTwin && !ops.has(first.pos) && !ops.has(firstTwin.pos)) {
        ops.set(first.pos, { node: first.node, drop: false });
        ops.set(firstTwin.pos, { node: firstTwin.node, drop: true });
      }
    }
    for (const [pos, { node, drop }] of [...ops].sort((a, b) => b[0] - a[0])) {
      if (drop) tr.delete(pos, pos + node.nodeSize);
      else tr.replaceWith(pos, pos + node.nodeSize, schema.nodes.latexInline.create(node.attrs, null, node.marks.filter((m) => m.type.name !== "insertion" && m.type.name !== "deletion")));
    }
  }

  // Remove on a flagged citation (step 8c-3): its key taken out of the citations in its
  // sentence (a citation of it alone deleted, with the space before it), as the user's
  // own edit (tracked when Track changes is on). `ops`: the reference's removal
  // (ref_log.js, from Python), logged in the same step when nothing else cites the key,
  // so one Undo brings both back. False when the sentence is gone; else whether the
  // reference goes (Python then removes it).
  function uncite(id, index, ops = null) {
    const line = comments().find((x) => x.id === id)?.citations?.[index];
    const range = markRange(editor.state.doc, "comment", id);
    if (!line || !flagged(line) || line.state || !range) return false;
    const doc = editor.state.doc;
    const chips = flaggedChips(doc, range, line);
    if (!chips.length) return false;
    const tr = editor.state.tr;
    editChips(tr, chips, (source) => withoutKey(source, line.key));
    const list = comments().map((c) => {
      if (c.id !== id) return c;
      const citations = c.citations.map((l, j) => (j === index ? { ...l, state: "removed" } : l));
      return { ...c, citations, resolved: c.resolved || settled(citations) };
    });
    tr.setDocAttribute("comments", list);
    const gone = !!ops?.length && !chipsCiting(tr.doc, line.key).length;
    if (gone) tr.setMeta(OWN_LOG, true).setDocAttribute("referenceLog", [...(tr.doc.attrs.referenceLog || []), logEntry(ops)]);
    editor.view.dispatch(tr);
    return { reference: gone };
  }

  // Replace with X on a flagged citation (step 8c-3 increment 2): in its sentence's
  // citations its key becomes `key`, the paper of suggestion `to` (once, if that one is
  // cited there already), as the user's own edit (tracked when Track changes is on).
  // `ops`: the new reference added (from Python); `drop`: the old one's removal, logged
  // only when nothing else cites it; all in the same step, one Undo. The flagged line
  // *Replaced by …*, the suggestion *Inserted*. False when the sentence is gone; else
  // whether the old reference goes.
  function recite(id, index, to, key, ops = null, drop = null) {
    const c = comments().find((x) => x.id === id);
    const line = c?.citations?.[index];
    const target = c?.citations?.[to];
    const range = markRange(editor.state.doc, "comment", id);
    if (!line || !flagged(line) || line.state || target?.kind !== "cite" || target.state || !range || !key) return false;
    const doc = editor.state.doc;
    const chips = flaggedChips(doc, range, line);
    if (!chips.length) return false;
    const tr = editor.state.tr;
    editChips(tr, chips, (source) => withKeysRenamed(source, { [line.key]: key }));
    const list = comments().map((x) => {
      if (x.id !== id) return x;
      const citations = x.citations.map((l, j) =>
        j === index ? { ...l, state: "replaced", replacedBy: target.who, with: key } : j === to ? { ...l, state: "inserted", key } : l,
      );
      return { ...x, citations, resolved: x.resolved || settled(citations) };
    });
    tr.setDocAttribute("comments", list);
    const gone = !!drop?.length && !chipsCiting(tr.doc, line.key).length;
    const logged = [...(ops || []), ...(gone ? drop : [])];
    if (logged.length) tr.setMeta(OWN_LOG, true).setDocAttribute("referenceLog", [...(tr.doc.attrs.referenceLog || []), logEntry(logged)]);
    editor.view.dispatch(tr);
    return { reference: gone };
  }

  // The cursor must be in a comment's marked text (a comment on several sentences: in
  // one of them), not just after it or between them, so clicking elsewhere in the
  // paragraph, or below it, closes its card.
  function followCursor() {
    const { from } = editor.state.selection;
    const $at = editor.state.doc.resolve(from);
    const here = new Set(
      [...($at.nodeAfter?.marks || []), ...($at.textOffset ? $at.nodeBefore?.marks || [] : [])]
        .filter((m) => m.type.name === "comment")
        .map((m) => m.attrs.id),
    );
    cards.follow(here);
  }

  // Clicking the page away from a card closes an empty card being written.
  const onPageDown = () => {
    const box = cards.draftBox();
    if (box && !box.value.trim()) surface.cancel();
  };
  page().addEventListener("mousedown", onPageDown);
  editor.on("transaction", cards.schedule);
  editor.on("selectionUpdate", followCursor);

  // Add as comment (PLAN.md §2.4): an AI tab answer on the passage it is about, by
  // "AI". False when the passage is gone.
  function addAI(passageId, text, question = "") {
    const range = markRange(editor.state.doc, "answerPassage", passageId);
    if (!range) return "";
    const id = newId();
    answers.set(passageId, id);
    const tr = editor.state.tr;
    tr.addMark(range.from, range.to, editor.schema.marks.comment.create({ id }));
    const data = { id, author: "AI", time: now(), text, resolved: false, replies: [] };
    if (question) data.question = question;
    setComments(tr, [...comments(), data]);
    store.show = true;
    cards.active = id;
    editor.view.dispatch(tr);
    requestAnimationFrame(() => {
      try {
        editor.view.domAtPos(range.from).node?.parentElement?.scrollIntoView({ block: "center", behavior: "smooth" });
      } catch {
        /* the passage scrolls into view on the next edit anyway */
      }
    });
    return id;
  }

  // The AI history's Show: a comment's card made active, its passage in view.
  function showComment(id) {
    const c = liveComments(editor.state.doc).find((x) => x.id === id);
    if (!c) return false;
    if (c.resolved && !store.showResolved) store.showResolved = true;
    store.show = true;
    cards.active = id;
    editor.chain().focus().setTextSelection(c.from).scrollIntoView().run();
    cards.active = id;
    cards.schedule();
    return true;
  }

  return {
    start,
    addAI,
    addCitations,
    citeAt,
    uncite,
    recite,
    citationLine: (id, index) => comments().find((x) => x.id === id)?.citations?.[index] ?? null,
    showComment,
    // The AI history's Show for an answer whose card is closed: its passage selected.
    selectPassage(id) {
      const range = markRange(editor.state.doc, "answerPassage", id);
      if (!range) return false;
      editor.chain().focus().setTextSelection(range).scrollIntoView().run();
      return true;
    },
    // The passage an answer is about: the selection now (Explain), or a range (Ask).
    remember(id, range) {
      const { from, to } = range || editor.state.selection;
      if (from >= to) return false;
      const tr = editor.state.tr.addMark(from, to, editor.schema.marks.answerPassage.create({ id }));
      editor.view.dispatch(tr.setMeta(NO_TRACK, true).setMeta("addToHistory", false));
      answers.set(id, null);
      told.set(id, "ready");
      return true;
    },
    hasPassage: (id) => !!markRange(editor.state.doc, "answerPassage", id),
    // The answer's card was closed: its passage is no longer needed.
    forget(id) {
      answers.delete(id);
      told.delete(id);
      const tr = editor.state.tr.removeMark(0, editor.state.doc.content.size, editor.schema.marks.answerPassage.create({ id }));
      if (tr.docChanged) editor.view.dispatch(tr.setMeta(NO_TRACK, true).setMeta("addToHistory", false));
    },
    target: () => commentTarget(editor.state),
    refresh: cards.schedule,
    redraw: cards.redraw,
    destroy() {
      page().removeEventListener("mousedown", onPageDown);
      editor.off("transaction", cards.schedule);
      editor.off("selectionUpdate", followCursor);
      cards.destroy();
    },
  };
}
