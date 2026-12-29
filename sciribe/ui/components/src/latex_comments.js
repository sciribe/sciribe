// Comments in the LaTeX view (PLAN.md §2.4, step 8a-2): the same comments as the Word
// view's, shown on the source. Python finds each comment's words in the LaTeX
// (core/latex/comments.py) and sends their places with the text; they are kept here,
// mapped through every edit, and sent back with the pending changes when the view is
// read into the document. Nothing is written into the source: the cards sit in a
// column beside it (comments.js), the passages are yellow.
//
// Replies, Resolve, Edit and Delete change the data here; Undo takes them back, and
// brings a comment's place back with text deleted and restored.
//
// CM is NiceGUI's CodeMirror module (the same copy as the editor's).

import { coversSentence, createCommentColumn, decideLines, flagged, newId, now, settled, withoutOlder } from "./comments.js";
import { latexCitesOf, latexRemoval, latexRenaming, withKeysRenamed } from "./cite_uses.js";
import { latexCitation } from "./cite_picker.js";
import { citedInLatex, latexJoins, referenceRemovals } from "./ai_citations.js";
import { logEntry } from "./ref_log.js";

import { tx } from "./text.js";
let nextUid = 1;
const withUid = (r) => (r.uid ? r : { ...r, uid: nextUid++ });
// Where a sentence of the Word view's text is in the LaTeX, whatever the formatting
// commands and escapes around its characters (core/latex/comments.py does the same):
// {from, to, cite}, cite before its closing punctuation; null when it isn't there.
const ESCAPES = { "\\": "\\textbackslash{}", "{": "\\{", "}": "\\}", "%": "\\%", "&": "\\&", "#": "\\#", "$": "\\$", "_": "\\_", "~": "\\textasciitilde{}", "^": "\\textasciicircum{}" };
const reEscape = (t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
// Formatting opened or closed, or a citation put in since (a second Insert there).
const BETWEEN = "(?:\\s*~?\\\\[A-Za-z]*cite[A-Za-z]*\\*?(?:\\[[^\\]]*\\])*\\{[^}]*\\}|\\\\[A-Za-z]+\\*?(?:\\{[\\w!.:-]*\\})*\\{|[{}])*";
const SPACE = "(?:\\s|~|\\\\\\\\(?:\\{\\})?)+";
const PIECE = /\\[A-Za-z]+\*?(?:\[[^\]]*\])*(?:\{[^}]*\})*|\$[^$]*\$|\s+|[^]/gu;
export function findInLatex(text, from, to, sentence) {
  const parts = [];
  for (const [t] of sentence.trim().matchAll(PIECE)) {
    if (/^\s+$/.test(t)) parts.push(SPACE);
    else if (t.length > 1) parts.push(reEscape(t)); // a command or maths, as written
    else parts.push(reEscape(ESCAPES[t] || t));
  }
  if (!parts.length) return null;
  const m = new RegExp(parts.join(BETWEEN), "u").exec(text.slice(from, to));
  if (!m) return null;
  const start = from + m.index;
  const end = start + m[0].length;
  let cite = end;
  while (cite > start && /[.!?;:"”’)\]}]/.test(text[cite - 1])) {
    if (text[cite - 1] === "}" && /\\[A-Za-z]*cite[A-Za-z]*\*?(?:\[[^\]]*\])*\{[^}]*\}$/.test(text.slice(start, cite))) break; // after a citation there
    cite--;
  }
  return { from: start, to: end, cite };
}

// `text` with `edits` ({ from, to, insert }) made.
const applied = (text, edits) => [...edits].sort((a, b) => b.from - a.from).reduce((t, e) => t.slice(0, e.from) + e.insert + t.slice(e.to), text);

const mapRange = (r, changes) => ({ ...r, from: changes.mapPos(r.from, 1), to: Math.max(changes.mapPos(r.from, 1), changes.mapPos(r.to, -1)) });

export function attachLatexComments(view, CM, store, { onChange, onCite, onOpenDoi, onRemove, onReplace, changes, references, refLog }) {
  const setEffect = CM.StateEffect.define(); // { list, ranges } from Python
  const listEffect = CM.StateEffect.define(); // the comments' data changed
  const addEffect = CM.StateEffect.define({ map: (rs, m) => rs.map((r) => mapRange(r, m)) });
  const removeEffect = CM.StateEffect.define({ map: (rs, m) => rs.map((r) => mapRange(r, m)) });
  const draftEffect = CM.StateEffect.define(); // a comment being written: {from, to} or null
  const passageEffect = CM.StateEffect.define(); // Find citations' passage: {id, from, to} or {id, gone}

  // Ranges whose text was deleted stay, empty: Python then knows the words are gone.
  const field = CM.StateField.define({
    create: () => ({ list: [], ranges: [], draft: null, passages: {} }),
    update(value, tr) {
      let { list, ranges, draft, passages } = value;
      if (tr.docChanged) {
        ranges = ranges.map((r) => mapRange(r, tr.changes));
        if (draft) {
          draft = mapRange(draft, tr.changes);
          if (draft.to <= draft.from) draft = null;
        }
        passages = Object.fromEntries(Object.entries(passages).map(([id, r]) => [id, mapRange(r, tr.changes)]));
      }
      for (const e of tr.effects) {
        if (e.is(setEffect)) ({ list, ranges } = e.value);
        else if (e.is(draftEffect)) draft = e.value;
        else if (e.is(passageEffect)) {
          passages = { ...passages };
          if (e.value.gone) delete passages[e.value.id];
          else passages[e.value.id] = { from: e.value.from, to: e.value.to };
        }
        else if (e.is(listEffect)) list = e.value;
        else if (e.is(addEffect)) ranges = [...ranges, ...e.value.map(withUid)];
        else if (e.is(removeEffect)) {
          const gone = new Set(e.value.map((r) => r.uid));
          ranges = ranges.filter((r) => !gone.has(r.uid));
        }
      }
      if (list === value.list && ranges === value.ranges && draft === value.draft && passages === value.passages) return value;
      return { list, ranges, draft, passages };
    },
  });

  // Undo: the data as it was; a passage's text deleted and brought back is commented again.
  const inverted = CM.invertedEffects.of((tr) => {
    const found = [];
    for (const e of tr.effects) {
      if (e.is(listEffect)) found.push(listEffect.of(tr.startState.field(field).list));
      else if (e.is(addEffect)) found.push(removeEffect.of(e.value));
      else if (e.is(removeEffect)) found.push(addEffect.of(e.value));
    }
    if (tr.docChanged) {
      const cut = [];
      tr.changes.iterChangedRanges((fromA, toA) => {
        for (const r of tr.startState.field(field).ranges) {
          const from = Math.max(fromA, r.from);
          const to = Math.min(toA, r.to);
          if (to > from) cut.push({ id: r.id, from, to });
        }
      });
      if (cut.length) found.push(addEffect.of(cut));
    }
    return found;
  });

  const decorations = CM.EditorView.decorations.compute([field], (state) => {
    const { ranges, draft } = state.field(field);
    const marks = ranges.filter((r) => r.to > r.from).map((r) => CM.Decoration.mark({ attributes: { "data-comment": r.id } }).range(r.from, r.to));
    if (draft) marks.push(CM.Decoration.mark({ class: "sc-comment-draft" }).range(draft.from, draft.to));
    return CM.Decoration.set(marks, true);
  });

  const value = () => view.state.field(field);

  // The comments whose passage is there, with the span of their places, in text order.
  function live() {
    const spans = new Map();
    for (const r of value().ranges) {
      if (r.to <= r.from) continue;
      const s = spans.get(r.id);
      if (!s) spans.set(r.id, { from: r.from, to: r.to });
      else spans.set(r.id, { from: Math.min(s.from, r.from), to: Math.max(s.to, r.to) });
    }
    return value()
      .list.filter((c) => spans.has(c.id))
      .map((c) => ({ ...c, ...spans.get(c.id) }))
      .sort((a, b) => a.from - b.from || b.to - a.to);
  }

  const host = view.scrollDOM;
  host.style.position = "relative";
  const surface = {
    decideChange: (change, accept) => changes?.decide([change], accept),
    live,
    list: () => value().list,
    setList(list) {
      view.dispatch({ effects: listEffect.of(list), userEvent: "comment" });
    },
    remove(id) {
      const gone = value().ranges.filter((r) => r.id === id);
      view.dispatch({
        effects: [listEffect.of(value().list.filter((c) => c.id !== id)), removeEffect.of(gone)],
        userEvent: "comment",
      });
    },
    top(pos) {
      const rect = host.getBoundingClientRect();
      const at = view.coordsAtPos(pos);
      const y = at ? at.top : view.documentTop + view.lineBlockAt(pos).top;
      return y - rect.top + host.scrollTop;
    },
    right() {
      const rect = host.getBoundingClientRect();
      return view.contentDOM.getBoundingClientRect().right - rect.left + host.scrollLeft;
    },
    // The LaTeX card widens into the area around it to make room for the cards.
    room() {
      const area = view.dom.closest(".sc-latex-card")?.parentElement;
      if (!area) return host.clientWidth;
      const pad = parseFloat(getComputedStyle(area).paddingLeft) + parseFloat(getComputedStyle(area).paddingRight);
      return area.clientWidth - pad;
    },
    draft: () => value().draft,
    post(text) {
      const range = value().draft;
      if (!range) return surface.cancel();
      const id = newId();
      cards.active = id;
      cards.dropDraft();
      view.dispatch({
        effects: [
          listEffect.of([...value().list, { id, author: store.me, time: now(), text, resolved: false, replies: [] }]),
          addEffect.of([{ id, from: range.from, to: range.to }]),
          draftEffect.of(null),
        ],
        userEvent: "comment",
      });
      view.focus();
    },
    cancel() {
      cards.dropDraft();
      if (value().draft) view.dispatch({ effects: draftEffect.of(null), annotations: CM.Transaction.addToHistory.of(false) });
      cards.schedule();
      view.focus();
    },
    focus: () => view.focus(),
  };
  const cards = createCommentColumn(host, store, surface, { scope: ".cm-content", onCite, onOpenDoi, onRemove, onReplace });

  // The innermost comment at the cursor has its card open; none closes it.
  function followCursor() {
    const head = view.state.selection.main.head;
    cards.follow(new Set(value().ranges.filter((r) => r.from <= head && head < r.to).map((r) => r.id)));
  }

  const listener = CM.EditorView.updateListener.of((u) => {
    const before = u.startState.field(field, false);
    const after = u.state.field(field);
    if (u.selectionSet) followCursor();
    if (u.docChanged || u.geometryChanged || u.viewportChanged || before !== after) cards.schedule();
    // The data changed here (not the text, which NiceGUI sends itself): read it in.
    if (before && before.list !== after.list && !u.transactions.some((t) => t.effects.some((e) => e.is(setEffect)))) onChange?.();
  });

  view.dispatch({ effects: CM.StateEffect.appendConfig.of([field, inverted, decorations, listener]) });

  // Clicking the text away from a card being written closes it when it's empty.
  const onTextDown = () => {
    const box = cards.draftBox();
    if (box && !box.value.trim()) surface.cancel();
  };
  view.contentDOM.addEventListener("mousedown", onTextDown);

  // What a new comment goes on: the selection in the paper's text, else the word at
  // the cursor; {from, to} or {reason}.
  function target() {
    const text = view.state.doc.toString();
    const { from, to, empty } = view.state.selection.main;
    const begin = text.indexOf("\\begin{document}");
    const end = text.indexOf("\\end{document}");
    const NONE = { reason: tx("editor.latex_comments.select_text_or_place_the") };
    if (begin < 0 || from < begin + "\\begin{document}".length || (end >= 0 && to > end)) {
      return { reason: tx("editor.latex_comments.comments_go_on_the_paper") };
    }
    if (!empty) return /[\p{L}\p{N}]/u.test(text.slice(from, to)) ? { from, to } : NONE;
    const WORD = /[\p{L}\p{N}_'’-]/u;
    let a = from;
    let b = from;
    if (!WORD.test(text[a] || "") && !WORD.test(text[a - 1] || "")) {
      while (a > 0 && !WORD.test(text[a - 1]) && text[a - 1] !== "\n") a--; // the word just before
      b = a;
    }
    while (a > 0 && WORD.test(text[a - 1])) a--;
    while (b < text.length && WORD.test(text[b])) b++;
    if (a === b || text[a - 1] === "\\") return NONE; // a command's name isn't a word
    return { from: a, to: b };
  }

  // New comment: "" when started; else why not ("name": the user's name first).
  function start() {
    const t = target();
    if (t.reason) return t.reason;
    if (!store.me) return "name";
    cards.dropDraft();
    store.show = true;
    cards.active = "draft";
    view.dispatch({ effects: draftEffect.of({ from: t.from, to: t.to }), annotations: CM.Transaction.addToHistory.of(false) });
    cards.render();
    cards.focusDraft();
    return "";
  }

  // Find citations' results (step 8a): one comment per paragraph, on its claims'
  // sentences, found in the passage. The ids added ([] when the passage is gone).
  function addCitations(passageId, groups) {
    const passage = value().passages[passageId];
    if (!passage || passage.to <= passage.from) return [];
    const text = view.state.doc.toString();
    const ranges = value().ranges;
    // Where each sentence is, and the comments already on it.
    const found = groups.map((g) => g.sentences.map((s) => ({ sentence: s, at: findInLatex(text, passage.from, passage.to, s) })).filter((x) => x.at));
    const touching = (at) => ranges.filter((r) => r.to > r.from && r.from < at.to && r.to > at.from);
    const near = new Set(found.flat().flatMap(({ at }) => touching(at).map((r) => r.id)));
    const older = withoutOlder(value().list, groups.flatMap((g) => g.sentences), near);
    const list = [...older.list];
    const fresh = [];
    const added = [];
    groups.forEach((group, n) => {
      if (!found[n].length) return;
      const id = newId();
      for (const { at } of found[n]) fresh.push({ id, from: at.from, to: at.to });
      list.push({ id, author: "AI", time: now(), text: group.text, resolved: false, replies: [], citations: group.lines });
      added.push(id);
    });
    if (!added.length) return [];
    // Removed comments go; one kept for other sentences leaves these ones.
    const kept = new Map(older.list.map((c) => [c.id, c]));
    const gone = ranges.filter((r) => older.removed.includes(r.id));
    for (const { sentence, at } of found.flat()) {
      for (const r of touching(at)) {
        const c = kept.get(r.id);
        if (c?.citations?.length && !c.resolved && !coversSentence(c, sentence) && !gone.includes(r)) gone.push(r);
      }
    }
    store.show = true;
    cards.active = added[0];
    view.dispatch({ effects: [listEffect.of(list), addEffect.of(fresh), removeEffect.of(gone)], userEvent: "comment" });
    return added;
  }

  // Insert: \cite{key} at the end of its sentence (joined to a citation there), as the
  // user's own edit (tracked when Track changes is on); false when the sentence is gone.
  // Insert: `~\\cite{key}` at the end of its sentence, joined to a citation there, as
  // the user's own edit (tracked when Track changes is on): the user chose it. `ops`:
  // the reference added for it (ref_log.js), logged in the same step, so one Undo takes
  // back both (step 8c-1). False when the sentence is gone.
  function citeAt(id, index, key, ops = null) {
    const line = value().list.find((c) => c.id === id)?.citations?.[index];
    if (!line) return false;
    const text = view.state.doc.toString();
    // From the comment's first highlighted piece to its last (a citation not in the
    // comment, the user's own say, splits it).
    const pieces = value().ranges.filter((x) => x.id === id && x.to > x.from);
    const span = pieces.length ? [{ from: Math.min(...pieces.map((x) => x.from)), to: Math.max(...pieces.map((x) => x.to)) }] : [];
    for (const r of span) {
      // Refine & cite's line (step 8c-2d): in the new wording while it is there, else in
      // the original sentence (the rewrite was rejected).
      // Without its citations: any there now are allowed between its words.
      const bare = (t) => t.replace(/\s*\\[A-Za-z]*cite[A-Za-z]*\*?(?:\[[^\]]*\])*\{[^}]*\}/g, "");
      const at = (line.revised && findInLatex(text, r.from, r.to, bare(line.revised))) || findInLatex(text, r.from, r.to, bare(line.sentence));
      if (!at) continue;
      const change = latexCitation(text, at.cite, key);
      // In the AI's new wording, still waiting for ✓ / ✕: the citation is part of that
      // change, so it goes if the rewrite is rejected.
      const within = (change && changes?.aiInsertAt(at.cite)) || "";
      const ref = ops?.find((o) => !o.before && o.after)?.after;
      const extra = within ? { within, ...(ref ? { added: ref } : {}) } : {};
      const list = value().list.map((c) => {
        if (c.id !== id) return c;
        const citations = c.citations.map((l, j) => (j === index ? { ...l, state: "inserted", key, ...extra } : l));
        return { ...c, citations, resolved: c.resolved || settled(citations) };
      });
      const effects = [listEffect.of(list)];
      if (ops?.length && refLog()) effects.push(refLog().add.of(logEntry(ops)));
      if (within) {
        const to = change.from + change.insert.length;
        effects.push(...changes.effects([{ kind: "ins", id: within, from: change.from, to }], {}, {}));
      }
      view.dispatch({
        changes: change || [],
        effects,
        selection: change ? { anchor: change.from + change.insert.length } : undefined,
        userEvent: within ? "input.ai" : "input.cite",
        scrollIntoView: true,
      });
      return true;
    }
    return false;
  }

  // A flagged citation's edits (`edits`, on the text) in a rewrite still waiting: the
  // AI's inserted runs they fall in kept around them, and the citation's copies in the
  // old wording (pending deletions there) changed by `fix` too, so rejecting the
  // rewrite doesn't bring the old key back; a copy that is then the same as the
  // inserted text next to it goes, that text left unmarked (the rewrite no longer
  // changes the citation). The effects; none when no pending change is touched (the
  // edit is then the user's own, tracked when Track changes is on).
  function pendingCopies(text, edits, fix) {
    if (!changes?.deletionsIn) return [];
    const cs = CM.ChangeSet.of(edits, text.length);
    const after = cs.apply(view.state.doc).toString();
    const runs = changes
      .insertionsIn(Math.min(...edits.map((e) => e.from)), Math.max(...edits.map((e) => e.to)))
      .filter(({ item }) => edits.some((e) => e.from >= item.from && e.to <= item.to));
    const seen = new Set();
    const olds = [];
    const texts = {};
    for (const { item: run } of runs) {
      for (const d of changes.deletionsIn(run.from, run.to)) {
        if (seen.has(d.item.uid)) continue;
        seen.add(d.item.uid);
        const latex = fix(d.latex);
        if (latex === d.latex) continue;
        texts[d.item.key] = latex;
        olds.push({ item: d.item, latex, at: cs.mapPos(d.item.at, -1) });
      }
    }
    if (!runs.length && !olds.length) return [];
    const drop = runs.map(({ item }) => item);
    const add = runs.map(({ item }) => ({ ...item, from: cs.mapPos(item.from, -1), to: cs.mapPos(item.to, 1) }));
    const moved = [];
    for (const o of olds) {
      if (!o.latex) {
        drop.push(o.item);
        continue;
      }
      // The old wording (deleted at the run's start) and the new (the run) both ending,
      // or both starting, with the same citation: it goes out of the change (Word view:
      // tidyCopies in comments.js).
      const run = add.find((r) => r.from === o.at);
      if (!run) continue;
      const fresh = after.slice(run.from, run.to);
      const cites = (t) => [...t.matchAll(/\\[A-Za-z]*cite[A-Za-z]*\*?(?:\[[^\]]*\])*\{[^}]*\}/g)];
      const tail = cites(o.latex).at(-1);
      if (tail && o.latex.endsWith(tail[0]) && fresh.endsWith(tail[0])) {
        const n = tail[0].length;
        o.latex = o.latex.slice(0, -n);
        run.to -= n;
      }
      const head = cites(o.latex)[0];
      if (head && head.index === 0 && run.to > run.from && after.slice(run.from, run.to).startsWith(head[0])) {
        const n = head[0].length;
        o.latex = o.latex.slice(n);
        run.from += n;
        drop.push(o.item);
        if (o.latex) moved.push({ ...o.item, uid: undefined, at: o.at + n });
      }
      texts[o.item.key] = o.latex;
      if (!o.latex && !drop.includes(o.item)) drop.push(o.item);
    }
    add.push(...moved.map(({ uid, ...item }) => item));
    return changes.amend({ texts, drop, add: add.filter((r) => r.to > r.from) });
  }

  // Remove on a flagged citation (step 8c-3): its key taken out of the \cite commands
  // in its sentence (one of it alone deleted, with the "~" or space before it), as the
  // user's own edit (tracked when Track changes is on). `ops`: the reference's removal
  // (from Python), logged in the same step when nothing else cites the key. False when
  // the sentence is gone; else whether the reference goes (Python then removes it).
  function uncite(id, index, ops = null) {
    const line = value().list.find((c) => c.id === id)?.citations?.[index];
    if (!line || !flagged(line) || line.state) return false;
    const text = view.state.doc.toString();
    const pieces = value().ranges.filter((x) => x.id === id && x.to > x.from);
    if (!pieces.length) return false;
    const from = Math.min(...pieces.map((x) => x.from));
    const to = Math.max(...pieces.map((x) => x.to));
    const sentence = line.sentence.replace(/\s*\\[A-Za-z]*cite[A-Za-z]*\*?(?:\[[^\]]*\])*\{[^}]*\}/g, "");
    // In its sentence; when that isn't to be found as it was (a rewrite waiting), the one
    // citation of the key in the passage, if there is only one.
    const at = findInLatex(text, from, to, sentence);
    const near = latexRemoval(text, line.key).filter((e) => e.from >= from - 1 && e.to <= to + 1);
    const edits = at ? near.filter((e) => e.from >= at.from - 1 && e.to <= at.to + 1) : near.length === 1 ? near : [];
    if (!edits.length) return false;
    const list = value().list.map((c) => {
      if (c.id !== id) return c;
      const citations = c.citations.map((l, j) => (j === index ? { ...l, state: "removed" } : l));
      return { ...c, citations, resolved: c.resolved || settled(citations) };
    });
    const effects = [listEffect.of(list), ...pendingCopies(text, edits, (latex) => applied(latex, latexRemoval(latex, line.key)))];
    const after = CM.ChangeSet.of(edits, text.length).apply(view.state.doc).toString();
    const gone = !!ops?.length && !citedInLatex(after, line.key) && !!refLog();
    if (gone) effects.push(refLog().add.of(logEntry(ops)));
    // "delete.cite": the reference's change is Python's own (not reported back).
    view.dispatch({ changes: edits, effects, userEvent: "delete.cite", scrollIntoView: true });
    return { reference: gone };
  }

  // Replace with X on a flagged citation (step 8c-3 increment 2): in the \cite commands
  // of its sentence its key becomes `key` (suggestion `to`'s paper), as the user's own
  // edit (tracked when Track changes is on); `ops` (the new reference) and `drop` (the
  // old one's removal, when nothing else cites it) logged in the same step. False when
  // the sentence is gone; else whether the old reference goes.
  function recite(id, index, to, key, ops = null, drop = null) {
    const c = value().list.find((x) => x.id === id);
    const line = c?.citations?.[index];
    const target = c?.citations?.[to];
    if (!line || !flagged(line) || line.state || target?.kind !== "cite" || target.state || !key) return false;
    const text = view.state.doc.toString();
    const pieces = value().ranges.filter((x) => x.id === id && x.to > x.from);
    if (!pieces.length) return false;
    const from = Math.min(...pieces.map((x) => x.from));
    const to2 = Math.max(...pieces.map((x) => x.to));
    const sentence = line.sentence.replace(/\s*\\[A-Za-z]*cite[A-Za-z]*\*?(?:\[[^\]]*\])*\{[^}]*\}/g, "");
    const at = findInLatex(text, from, to2, sentence);
    const near = latexCitesOf(text, line.key).filter((e) => e.from >= from && e.to <= to2 + 1);
    const edits = (at ? near.filter((e) => e.from >= at.from && e.to <= at.to + 1) : near.length === 1 ? near : []).map((e) => ({
      from: e.from,
      to: e.to,
      insert: withKeysRenamed(e.source, { [line.key]: key }),
    }));
    if (!edits.length) return false;
    const list = value().list.map((x) => {
      if (x.id !== id) return x;
      const citations = x.citations.map((l, j) =>
        j === index ? { ...l, state: "replaced", replacedBy: target.who, with: key } : j === to ? { ...l, state: "inserted", key } : l,
      );
      return { ...x, citations, resolved: x.resolved || settled(citations) };
    });
    const effects = [listEffect.of(list), ...pendingCopies(text, edits, (latex) => applied(latex, latexRenaming(latex, { [line.key]: key })))];
    const after = CM.ChangeSet.of(edits, text.length).apply(view.state.doc).toString();
    const gone = !!drop?.length && !citedInLatex(after, line.key);
    const logged = [...(ops || []), ...(gone ? drop : [])];
    if (logged.length && refLog()) effects.push(refLog().add.of(logEntry(logged)));
    // "delete.cite": the references' change is Python's own (not reported back).
    view.dispatch({ changes: edits, effects, userEvent: "delete.cite", scrollIntoView: true });
    return { reference: gone };
  }

  // A decision on changes in this view (latex_changes.js): the lines of AI citations
  // decided with them, accepted citations joined to the one before, and the references
  // added for rejected ones removed when nothing else cites them.
  function deciding({ ids, accept, inserted, changes: decided }) {
    const set = new Set(ids);
    const { list, drop } = decideLines(value().list, accept ? set : new Set(), accept ? new Set() : set);
    const text = view.state.doc.toString();
    const joins = accept ? latexJoins(text, inserted) : [];
    const effects = list !== value().list ? [listEffect.of(list)] : [];
    if (drop.length) {
      const after = CM.ChangeSet.of(decided, text.length).apply(view.state.doc).toString();
      const ops = referenceRemovals(drop, references, (key) => citedInLatex(after, key));
      if (ops.length && refLog()) effects.push(refLog().add.of(logEntry(ops)));
    }
    return { changes: joins, effects };
  }

  return {
    // Python's comments and their places in `text`; applied once the editor holds it.
    set(payload) {
      const apply = () =>
        view.dispatch({
          effects: setEffect.of({ list: payload.comments || [], ranges: (payload.commentRanges || []).map(withUid) }),
          annotations: CM.Transaction.addToHistory.of(false),
        });
      if (view.state.doc.toString() === payload.text) return apply();
      let tries = 0;
      const wait = () => {
        if (view.state.doc.toString() === payload.text) apply();
        else if (++tries < 60) setTimeout(wait, 50);
      };
      setTimeout(wait, 0);
    },
    // For the sync: the data, and where each comment is now (empty where its text went).
    get() {
      const { list, ranges } = value();
      return { comments: list, commentRanges: ranges.map(({ uid, ...r }) => r) };
    },
    start,
    target,
    addCitations,
    citeAt,
    uncite,
    recite,
    deciding,
    // An AI comment on text an AI result puts in (Refine & cite's papers, step 8c-2):
    // the effects adding it, in the step that puts the text in; `items`: the result's
    // changes, positions in the text after it.
    // On the whole passage (`span`, step 8c-2d: a line finds its sentence there, in the
    // new wording or the original).
    effectsFor(comment, items, span = null) {
      const runs = items.filter((i) => i.kind === "ins");
      if (!runs.length && !span) return [];
      const from = Math.min(...runs.map((i) => i.from), span ? span.from : Infinity);
      const to = Math.max(...runs.map((i) => i.to), span ? span.to : -Infinity);
      const data = { id: comment.id, author: "AI", time: now(), text: comment.text, resolved: false, replies: [], citations: comment.lines };
      return [listEffect.of([...value().list, data]), addEffect.of([{ id: comment.id, from, to }])];
    },
    // Its card open, the cursor at the start of its text so that it stays open.
    open(id) {
      const r = value().ranges.find((x) => x.id === id && x.to > x.from);
      store.show = true;
      cards.active = id;
      if (r) view.dispatch({ selection: { anchor: r.from }, scrollIntoView: true });
      cards.schedule();
    },
    citationLine: (id, index) => value().list.find((x) => x.id === id)?.citations?.[index] ?? null,
    // Find citations' passage: the selection now; kept until the results are placed.
    remember(id, range) {
      const { from, to } = range || view.state.selection.main;
      if (from >= to) return false;
      view.dispatch({ effects: passageEffect.of({ id, from, to }), annotations: CM.Transaction.addToHistory.of(false) });
      return true;
    },
    forget(id) {
      if (value().passages[id]) view.dispatch({ effects: passageEffect.of({ id, gone: true }), annotations: CM.Transaction.addToHistory.of(false) });
    },
    // Comments Python couldn't place in the document (on LaTeX commands only): gone here too.
    drop(ids) {
      const gone = value().ranges.filter((r) => ids.includes(r.id));
      view.dispatch({
        effects: [listEffect.of(value().list.filter((c) => !ids.includes(c.id))), removeEffect.of(gone)],
        annotations: CM.Transaction.addToHistory.of(false),
      });
    },
    refresh: cards.schedule,
    redraw: cards.redraw,
    destroy() {
      view.contentDOM.removeEventListener("mousedown", onTextDown);
      cards.destroy();
    },
  };
}
