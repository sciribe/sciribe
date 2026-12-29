// Pending changes in the LaTeX view (PLAN.md §2.4, Phase 3 step 10a).
//
// Python sends the LaTeX view's text with its pending changes as ranges
// (core/latex/tracked.py): an inserted run { kind: "ins", id, from, to } and a place
// where text was deleted { kind: "del", key, at }, with each change's author and each
// deletion's text. They are kept here, mapped through every edit: inserted text has
// the Word view's green, deleted text is a struck-through mark that is not part of the
// source (it can't be edited or copied), and each change ends with its author tag and
// ✓ / ✕. `get()` gives them back, mapped, for the sync to the document.
//
// With Track changes on (step 10c), the user's own edits become such changes, as in
// the Word view (track_edits.js): typed or pasted text an insertion, deleted text a
// deletion mark, both with their name; deleting a pending insertion removes it; a run
// of typing or deleting next to their own change joins it; replacing a selection is
// one change, the old text struck, the new after it. Blank lines between paragraphs
// are not deleted with the text around them, and a deletion of only a blank line (two
// paragraphs joined) is not tracked. Not tracked: the preamble, the authors and the
// keywords (chips in the Word view), formatting from the toolbar, AI results,
// decisions, Undo and Redo.
//
// CM is NiceGUI's CodeMirror module (the same copy as the editor's).

import { authorTag, smallButton } from "./tracked_changes.js";

import { tx } from "./text.js";
let nextUid = 1;

// A chip's deletion mark follows a term (then a comma or the line's end comes next),
// or, before the first term, precedes it.
const chipAfter = (doc, at) => [",", "\n", ""].includes(doc.sliceString(at, at + 1));
const withUid = (item) => (item.uid ? item : { ...item, uid: nextUid++ });

function mapItem(item, changes) {
  if (item.kind === "del") return { ...item, at: changes.mapPos(item.at, -1) };
  return { ...item, from: changes.mapPos(item.from, 1), to: changes.mapPos(item.to, -1) };
}

const alive = (item) => item.kind === "del" || item.to > item.from;
const newId = () => `u${Math.random().toString(36).slice(2, 10)}`;
const BLANK = /\n[ \t]*\n[\s]*/g;

// Where the user's edits are not tracked: the preamble, the authors (\author{…}), the
// keywords environment, and anything after \end{document}.
function untracked(doc) {
  const text = doc.toString();
  const zones = [];
  const begin = text.indexOf("\\begin{document}");
  zones.push([0, begin < 0 ? text.length : begin + "\\begin{document}".length]);
  const end = text.indexOf("\\end{document}");
  if (end >= 0) zones.push([end, text.length]);
  const author = text.indexOf("\\author{", Math.max(begin, 0));
  if (author >= 0) {
    let depth = 0;
    for (let i = author + "\\author".length; i < text.length; i++) {
      if (text[i] === "\\") i++;
      else if (text[i] === "{") depth++;
      else if (text[i] === "}" && --depth === 0) {
        zones.push([author, i + 1]);
        break;
      }
    }
  }
  for (const m of text.matchAll(/\\begin\{(IEEEkeywords|keywords)\}[\s\S]*?\\end\{\1\}/g)) zones.push([m.index, m.index + m[0].length]);
  return zones;
}
const start = (item) => (item.kind === "del" ? item.at : item.from);
const end = (item) => (item.kind === "del" ? item.at : item.to);

export function attachLatexChanges(view, CM, { onChange, onDecided, onDeciding }) {
  const setEffect = CM.StateEffect.define(); // { items, authors, deleted }
  const addEffect = CM.StateEffect.define({ map: (items, mapping) => items.map((i) => mapItem(i, mapping)) });
  const removeEffect = CM.StateEffect.define({ map: (items, mapping) => items.map((i) => mapItem(i, mapping)) });
  const infoEffect = CM.StateEffect.define(); // { authors, deleted } of new changes

  const field = CM.StateField.define({
    create: () => ({ items: [], authors: {}, deleted: {} }),
    update(value, tr) {
      let { items, authors, deleted } = value;
      if (tr.docChanged) items = items.map((i) => mapItem(i, tr.changes)).filter(alive);
      for (const e of tr.effects) {
        if (e.is(setEffect)) ({ items, authors, deleted } = e.value);
        else if (e.is(addEffect)) items = [...items, ...e.value.map(withUid)];
        else if (e.is(infoEffect)) {
          authors = { ...authors, ...e.value.authors };
          deleted = { ...deleted, ...e.value.deleted };
        }
        else if (e.is(removeEffect)) {
          const gone = new Set(e.value.map((i) => i.uid));
          items = items.filter((i) => !gone.has(i.uid));
        }
      }
      if (items === value.items && authors === value.authors) return value;
      items = joined([...items].sort((a, b) => start(a) - start(b) || (a.kind === "del" ? -1 : 1)));
      return { items, authors, deleted };
    },
  });

  // Inserted runs of one change that touch or overlap become one.
  function joined(items) {
    const out = [];
    for (const item of items) {
      const prev = item.kind === "ins" && out.findLast((i) => i.kind === "ins" && i.id === item.id && i.to >= item.from);
      if (prev) prev.to = Math.max(prev.to, item.to);
      else out.push(item.kind === "ins" ? { ...item } : item);
    }
    return out;
  }

  // ------------------------------------------------------------ the user's edits
  const tracking = { on: false, author: "" };

  const tracker = CM.EditorState.transactionFilter.of((tr) => {
    if (!tracking.on || !tracking.author || !tr.docChanged) return tr;
    if (!(tr.isUserEvent("input") || tr.isUserEvent("delete") || tr.isUserEvent("move.drop")) || tr.isUserEvent("input.ai")) return tr;
    // Our own changes (an AI result, a decision) are already what they should be;
    // other effects (CodeMirror's announcements) go along.
    if (tr.effects.some((e) => e.is(setEffect) || e.is(addEffect) || e.is(removeEffect) || e.is(infoEffect))) return tr;
    return trackedSpec(tr) || tr;
  });

  // The transaction as tracked changes: the deleted text kept as deletion marks
  // instead (except pending insertions and blank lines), the inserted text marked.
  function trackedSpec(tr) {
    const state = tr.startState;
    const doc = state.doc;
    const value = state.field(field);
    const me = tracking.author;
    const edits = [];
    tr.changes.iterChanges((fromA, toA, _fromB, _toB, text) => edits.push({ fromA, toA, inserted: text.toString() }));
    const zones = untracked(doc);
    if (edits.some((e) => zones.some(([a, b]) => e.fromA < b && e.toA > a) || zones.some(([a, b]) => e.fromA > a && e.fromA < b))) return null;
    const insItems = value.items.filter((i) => i.kind === "ins");
    const whoOf = (item) => value.authors[changeId(value, item)] || "AI";
    // Line breaks only (Enter, or two paragraphs joined): not tracked, as in the Word
    // view, where paragraph breaks aren't.
    const breaks = edits.every((e) => /^\s*$/.test(e.inserted) && /^\s*$/.test(doc.sliceString(e.fromA, e.toA)) && /\n/.test(e.inserted + doc.sliceString(e.fromA, e.toA)));
    if (breaks) return null;
    const changes = [];
    const plans = [];
    for (const e of edits) {
      // The deleted range in pieces: gone (a pending insertion), kept (a blank line),
      // struck (the rest).
      const cuts = new Set([e.fromA, e.toA]);
      for (const i of insItems) for (const p of [i.from, i.to]) if (p > e.fromA && p < e.toA) cuts.add(p);
      const slice = doc.sliceString(e.fromA, e.toA);
      const blanks = [...slice.matchAll(BLANK)].map((m) => [e.fromA + m.index, e.fromA + m.index + m[0].length]);
      for (const [a, b] of blanks) cuts.add(a).add(b);
      const points = [...cuts].sort((a, b) => a - b);
      const pieces = [];
      for (let k = 0; k + 1 < points.length; k++) {
        const [a, b] = [points[k], points[k + 1]];
        if (b <= a) continue;
        const kind = insItems.some((i) => i.from <= a && b <= i.to) ? "gone" : blanks.some(([x, y]) => x <= a && b <= y) ? "keep" : "struck";
        const last = pieces.at(-1);
        if (last && last.kind === kind) last.to = b;
        else pieces.push({ kind, from: a, to: b });
      }
      // Only blank lines deleted (paragraphs joined): not tracked, as in the Word view.
      if (pieces.length && pieces.every((p) => p.kind === "keep") && !e.inserted) {
        plans.push({ e, pieces: [{ kind: "gone", from: e.fromA, to: e.toA }] });
      } else plans.push({ e, pieces });
    }
    // The new document's changes: every piece but the kept ones removed, the inserted
    // text at the start.
    for (const { e, pieces } of plans) {
      let insert = e.inserted;
      const removed = pieces.filter((p) => p.kind !== "keep");
      if (!removed.length || removed[0].from !== e.fromA) {
        if (insert) changes.push({ from: e.fromA, insert });
        insert = "";
      }
      for (const p of removed) {
        changes.push({ from: p.from, to: p.to, insert });
        insert = "";
      }
    }
    const set = CM.ChangeSet.of(changes, doc.length);
    const add = [];
    const remove = [];
    const authors = {};
    const deleted = {};
    let head = null;
    for (const { e, pieces } of plans) {
      // The user's change next to this edit, to join.
      const ownDels = value.items.filter((i) => i.kind === "del" && whoOf(i) === me && i.at >= e.fromA && i.at <= e.toA);
      const ownIns = insItems.find((i) => whoOf(i) === me && i.from <= e.toA && i.to >= e.fromA);
      const id = (ownDels[0] && changeId(value, ownDels[0])) || ownIns?.id || newId();
      authors[id] = me;
      // Struck pieces between kept blank lines become one deletion each, with the
      // user's deletions already there, in their order.
      const groups = [[]];
      for (const p of pieces) {
        if (p.kind === "keep") groups.push([]);
        else if (p.kind === "struck") groups.at(-1).push(p);
      }
      for (const group of groups.filter((g) => g.length)) {
        const from = group[0].from;
        const to = group.at(-1).to;
        const parts = group.map((p) => ({ at: p.from, order: 1, text: doc.sliceString(p.from, p.to) }));
        for (const d of ownDels) {
          if (d.at < from || d.at > to) continue;
          parts.push({ at: d.at, order: 0, text: value.deleted[d.key]?.latex || "" });
          remove.push(d);
        }
        parts.sort((a, b) => a.at - b.at || a.order - b.order);
        const key = `${id}-${newId()}`;
        deleted[key] = { id, latex: parts.map((p) => p.text).join("") };
        add.push({ kind: "del", key, at: set.mapPos(from, -1) });
      }
      if (e.inserted) {
        const at = set.mapPos(e.fromA, -1);
        const end = at + e.inserted.length;
        add.push({ kind: "ins", id, from: at, to: end });
        // Typed inside someone else's inserted run: that run is cut around it.
        for (const i of insItems) {
          if (whoOf(i) === me || !(i.from < e.fromA && e.fromA < i.to)) continue;
          remove.push(i);
          add.push({ ...i, uid: undefined, from: set.mapPos(i.from, 1), to: at }, { ...i, uid: undefined, from: end, to: set.mapPos(i.to, -1) });
        }
        head = end;
      } else head = set.mapPos(e.fromA, -1);
    }
    const effects = [...tr.effects, infoEffect.of({ authors, deleted })];
    if (remove.length) effects.push(removeEffect.of(remove));
    // With their uid now, so that Undo can take them away again.
    if (add.length) effects.push(addEffect.of(add.map(({ uid, ...i }) => withUid(i))));
    // A selection the edit set itself (Insert → Equation's cursor inside it) is kept when
    // nothing was deleted, as the text is then where the edit put it.
    const own = tr.selection && edits.every((e) => e.toA === e.fromA) ? tr.selection : null;
    const selection = own || (plans.length === 1 && head !== null ? { anchor: head } : state.selection.map(set));
    return { changes: set, effects, selection, scrollIntoView: true, userEvent: tr.annotation(CM.Transaction.userEvent) };
  }

  // Undo brings back what an edit or a decision took away: the inserted runs it cut,
  // and the ranges it removed.
  const inverted = CM.invertedEffects.of((tr) => {
    const found = [];
    const removed = new Set();
    for (const e of tr.effects) {
      if (e.is(removeEffect)) for (const i of e.value) removed.add(i.uid);
      if (e.is(addEffect)) found.push(removeEffect.of(e.value));
      else if (e.is(removeEffect)) found.push(addEffect.of(e.value));
      else if (e.is(infoEffect)) {
        // A deletion's text edited (amend): Undo puts the old text back.
        const was = tr.startState.field(field).deleted;
        const back = Object.fromEntries(Object.keys(e.value.deleted || {}).filter((k) => k in was).map((k) => [k, was[k]]));
        if (Object.keys(back).length) found.push(infoEffect.of({ authors: {}, deleted: back }));
      }
    }
    if (tr.docChanged) {
      const before = tr.startState.field(field).items;
      const cut = [];
      tr.changes.iterChangedRanges((fromA, toA) => {
        for (const item of before) {
          if (item.kind !== "ins" || removed.has(item.uid) || item.to <= fromA || item.from >= toA) continue;
          const from = Math.max(fromA, item.from);
          const to = Math.min(toA, item.to);
          if (to > from) cut.push({ ...item, from, to });
        }
      });
      if (cut.length) found.push(addEffect.of(cut));
    }
    return found;
  });

  class DeletedWidget extends CM.WidgetType {
    constructor(text, title, id) {
      super();
      this.text = text;
      this.title = title;
      this.id = id;
    }
    eq(other) {
      return other.text === this.text && other.title === this.title && other.id === this.id;
    }
    toDOM() {
      const span = document.createElement("span");
      span.className = "sc-del sc-cm-del";
      span.textContent = this.text;
      span.title = this.title;
      if (this.id) span.dataset.change = this.id;
      return span;
    }
    ignoreEvent() {
      return true;
    }
  }

  // The change's author at its end; ✓ / ✕ are on the card (ChangeCard below). A
  // click on it puts the cursor at the change, which shows the card.
  class ButtonsWidget extends CM.WidgetType {
    constructor(id, author) {
      super();
      this.id = id;
      this.author = author;
    }
    eq(other) {
      return other.id === this.id && other.author === this.author;
    }
    toDOM() {
      const box = document.createElement("span");
      box.className = "sc-change-buttons sc-cm-change-buttons";
      box.dataset.change = this.id;
      const tag = authorTag(this.author);
      tag.addEventListener("mousedown", (event) => {
        event.preventDefault();
        const g = groupOf(this.id);
        if (!g) return;
        view.dispatch({ selection: { anchor: g.from }, scrollIntoView: true });
        view.focus();
      });
      box.append(tag);
      return box;
    }
    ignoreEvent() {
      return true;
    }
  }

  const author = (state, id) => state.authors[id] || "AI";
  const changeId = (state, item) => (item.kind === "del" ? state.deleted[item.key]?.id : item.id);

  // A keyword chip is shown with its separator, on the side of the term it follows.
  function deletedText(doc, state, item) {
    const d = state.deleted[item.key];
    if (!d) return "";
    if (!d.chip) return d.latex;
    return chipAfter(doc, item.at) ? `, ${d.chip}` : `${d.chip}, `;
  }

  // The change whose card shows (its id, or null).
  const focusEffect = CM.StateEffect.define();
  const focusField = CM.StateField.define({
    create: () => null,
    update(value, tr) {
      for (const e of tr.effects) if (e.is(focusEffect)) value = e.value;
      return value;
    },
  });

  const decorations = CM.EditorView.decorations.compute([field, focusField], (state) => {
    const value = state.field(field);
    const ranges = [];
    const last = new Map(); // change id -> where its ✓ / ✕ go
    for (const item of value.items) {
      const id = changeId(value, item);
      if (!id) continue;
      const who = author(value, id);
      if (item.kind === "del") {
        const title = tx("editor.latex_changes.pending_deletion", { who });
        ranges.push(CM.Decoration.widget({ widget: new DeletedWidget(deletedText(state.doc, value, item), title, id), side: -1 }).range(item.at));
      } else {
        ranges.push(
          CM.Decoration.mark({ class: "sc-ins", attributes: { title: tx("editor.latex_changes.pending_acceptance", { who }), "data-change": id } }).range(item.from, item.to),
        );
      }
      last.set(id, Math.max(last.get(id) ?? 0, end(item)));
    }
    for (const [id, at] of last) {
      ranges.push(CM.Decoration.widget({ widget: new ButtonsWidget(id, author(value, id)), side: 1 }).range(at));
    }
    // The whole change lightly highlighted while its card shows.
    const focus = state.field(focusField);
    const items = value.items.filter((i) => changeId(value, i) === focus);
    if (items.length) {
      const from = Math.min(...items.map(start));
      const to = Math.max(...items.map(end));
      if (to > from) ranges.push(CM.Decoration.mark({ class: "sc-change-focus" }).range(from, to));
    }
    return CM.Decoration.set(ranges, true);
  });

  // Report each change of the ranges (not of the text, which NiceGUI sends itself).
  const listener = CM.EditorView.updateListener.of((update) => {
    const before = update.startState.field(field, false); // absent in the update that adds it
    const after = update.state.field(field);
    if (before !== after && !update.transactions.some((t) => t.effects.some((e) => e.is(setEffect)))) {
      if (!update.docChanged) onChange?.();
    }
  });

  view.dispatch({ effects: CM.StateEffect.appendConfig.of([field, focusField, inverted, decorations, listener, tracker]) });

  // A change's extent: { from, to } over its pieces, or null.
  function groupOf(id) {
    const state = view.state.field(field);
    const items = state.items.filter((i) => changeId(state, i) === id);
    if (!items.length) return null;
    return { from: Math.min(...items.map(start)), to: Math.max(...items.map(end)) };
  }

  // The change at the cursor: the selection inside one.
  function changeAtCursor() {
    const state = view.state.field(field);
    const { from, to } = view.state.selection.main;
    const item = state.items.find((i) => changeId(state, i) && start(i) <= from && to <= end(i));
    return item ? changeId(state, item) : null;
  }

  const card = new ChangeCard();
  view.dispatch({ effects: CM.StateEffect.appendConfig.of([CM.EditorView.updateListener.of((u) => card.update(u))]) });

  // The ✓ / ✕ card, as in the Word view (tracked_changes.js): beside the line of the
  // piece under the mouse, or at the cursor when it is in a change; in the margin kept
  // free on the right while the text has changes, so no text is covered.
  function ChangeCard() {
    const el = document.createElement("div");
    el.className = "sc-change-card";
    el.style.display = "none";
    document.body.append(el);
    let hovered = null; // { id, el, y }
    let timer = null;
    let pinned = false; // after an AI result, until the cursor leaves its change
    let shownId = null;
    const leave = () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        hovered = null;
        show();
      }, 350);
    };
    el.addEventListener("mouseenter", () => clearTimeout(timer));
    el.addEventListener("mouseleave", leave);
    view.dom.addEventListener("mousemove", (event) => {
      const target = event.target.closest?.("[data-change]");
      if (!target || !view.dom.contains(target)) return leave();
      clearTimeout(timer);
      hovered = { id: target.dataset.change, el: target, y: event.clientY };
      show();
    });
    view.dom.addEventListener("mouseout", (event) => {
      if (!view.dom.contains(event.relatedTarget)) leave();
    });
    window.addEventListener("scroll", () => show(), true);
    window.addEventListener("resize", () => show());
    new ResizeObserver(() => show()).observe(view.dom);

    function highlight(id) {
      if (view.state.field(focusField) === id) return;
      setTimeout(() => {
        if (view.state.field(focusField) !== id && shownId === id) view.dispatch({ effects: focusEffect.of(id), annotations: CM.Transaction.addToHistory.of(false) });
      }, 0);
    }

    function show() {
      let id = null;
      let rect = null;
      if (hovered && hovered.el.isConnected && groupOf(hovered.id)) {
        id = hovered.id;
        const rects = [...hovered.el.getClientRects()];
        rect = rects.find((r) => hovered.y >= r.top - 2 && hovered.y <= r.bottom + 2) || rects[0];
      } else if ((view.hasFocus || pinned) && (id = changeAtCursor())) {
        rect = view.coordsAtPos(view.state.selection.main.head);
      }
      const shown = view.dom.getClientRects().length > 0;
      view.dom.classList.toggle("sc-cm-changes", view.state.field(field).items.length > 0);
      shownId = id && rect && shown ? id : null;
      highlight(shownId);
      if (!shownId) {
        el.style.display = "none";
        el.dataset.change = "";
        return;
      }
      if (el.dataset.change !== id) {
        el.dataset.change = id;
        const who = author(view.state.field(field), id);
        const choose = (accept) => () => {
          hovered = null;
          pinned = false;
          decide([id], accept);
          show();
        };
        el.replaceChildren(
          authorTag(who),
          smallButton("icon:checkmark", "sc-ok", tx("editor.latex_changes.accept_the_change_by", { who }), choose(true)),
          smallButton("icon:dismiss", "sc-no", tx("editor.latex_changes.reject_the_change_by", { who }), choose(false)),
        );
      }
      el.style.display = "flex";
      const height = el.offsetHeight || 26;
      const width = el.offsetWidth || 80;
      const content = view.contentDOM.getBoundingClientRect();
      const pad = parseFloat(getComputedStyle(view.contentDOM).paddingRight) || 0;
      const side = content.right - pad + 8;
      if (pad >= width + 8 && side + width <= window.innerWidth - 4) {
        el.style.top = `${(rect.top + rect.bottom) / 2 - height / 2}px`;
        el.style.left = `${side}px`;
        return;
      }
      const above = rect.top - height - 4;
      el.style.top = `${above > 4 ? above : rect.bottom + 4}px`;
      el.style.left = `${Math.max(4, Math.min(rect.left, window.innerWidth - width - 4))}px`;
    }

    return {
      update(u) {
        if (pinned && u.selectionSet && !changeAtCursor()) pinned = false;
        if (u.docChanged || u.selectionSet || u.focusChanged || u.transactions.some((t) => t.effects.length)) {
          if (u.transactions.some((t) => t.effects.some((e) => e.is(focusEffect))) && !u.docChanged && !u.selectionSet) return;
          // Measured after CodeMirror lays out the update.
          requestAnimationFrame(show);
        }
      },
      pin() {
        pinned = true;
        requestAnimationFrame(show);
      },
    };
  }

  // ------------------------------------------------------------------ decisions
  // Accept: the mark goes, the text stays. Reject: an insertion's text goes, a
  // deletion's text comes back. One step for Undo; reported to the AI history.
  function decide(ids, accept) {
    const state = view.state.field(field);
    const chosen = state.items.filter((i) => !ids || ids.includes(changeId(state, i)));
    if (!chosen.length) return false;
    const changes = [];
    for (const item of chosen) {
      if (accept) continue;
      if (item.kind === "ins") changes.push(item.chip ? chipGone(view.state.doc, item) : { from: item.from, to: item.to, insert: "" });
      else {
        const d = state.deleted[item.key];
        if (d && !d.chip) changes.push({ from: item.at, insert: d.latex });
        if (d?.chip) changes.push(chipBack(view.state.doc, item.at, d.chip));
      }
    }
    // What follows from the decision, in the same step (an AI citation's comment line and
    // reference, ai_citations.js): more changes to the text as it was, and effects.
    const decidedIds = [...new Set(chosen.map((i) => changeId(state, i)))];
    const inserted = chosen.filter((i) => i.kind === "ins").map(({ from, to }) => ({ from, to }));
    const extra = onDeciding?.({ ids: decidedIds, accept, inserted, changes: merged(changes) }) || {};
    view.dispatch({
      changes: merged([...changes, ...(extra.changes || [])]),
      effects: [removeEffect.of(chosen), ...(extra.effects || [])],
      userEvent: "review",
    });
    const decided = {};
    for (const item of chosen) decided[changeId(state, item)] = accept ? "accepted" : "rejected";
    onDecided?.(decided);
    return true;
  }

  // Removals that touch (two chips sharing a separator) become one.
  function merged(changes) {
    const sorted = [...changes].sort((a, b) => a.from - b.from || (a.to ?? a.from) - (b.to ?? b.from));
    const out = [];
    for (const c of sorted) {
      const prev = out.at(-1);
      const removes = (x) => x.to !== undefined && !x.insert;
      if (prev && removes(prev) && removes(c) && c.from <= prev.to) prev.to = Math.max(prev.to, c.to);
      else out.push({ ...c });
    }
    return out;
  }

  // A rejected keyword chip takes its separator with it: the one after it, else the
  // one before.
  function chipGone(doc, item) {
    const after = /^,[ \t]*/.exec(doc.sliceString(item.to, item.to + 8));
    if (after) return { from: item.from, to: item.to + after[0].length, insert: "" };
    const before = /,[ \t]*$/.exec(doc.sliceString(Math.max(0, item.from - 8), item.from));
    return { from: before ? item.from - before[0].length : item.from, to: item.to, insert: "" };
  }

  // A keyword chip pending deletion comes back beside the term it was written after.
  function chipBack(doc, at, chip) {
    return { from: at, insert: chipAfter(doc, at) ? `, ${chip}` : `${chip}, ` };
  }

  function select(items) {
    if (!items.length) return false;
    const from = Math.min(...items.map(start));
    const to = Math.max(...items.map(end));
    view.dispatch({ selection: { anchor: from, head: to }, scrollIntoView: true });
    view.focus();
    return true;
  }

  return {
    // Track changes on or off, with the name written into the user's changes.
    setTracking(on, author) {
      tracking.on = !!on;
      tracking.author = author || "";
    },
    isTracking: () => tracking.on && !!tracking.author,
    // Python's ranges for `text`; applied once the editor holds that text.
    set(payload) {
      const apply = () => {
        const items = (payload.ranges || []).map(withUid);
        view.dispatch({
          effects: setEffect.of({ items, authors: payload.authors || {}, deleted: payload.deleted || {} }),
          annotations: CM.Transaction.addToHistory.of(false),
        });
      };
      if (view.state.doc.toString() === payload.text) return apply();
      // NiceGUI sends the text separately; wait for it (briefly).
      let tries = 0;
      const wait = () => {
        if (view.state.doc.toString() === payload.text) apply();
        else if (++tries < 60) setTimeout(wait, 50);
      };
      setTimeout(wait, 0);
    },
    get() {
      const state = view.state.field(field);
      const ranges = state.items.map(({ uid, ...r }) => r);
      return { text: view.state.doc.toString(), ranges, authors: state.authors, deleted: state.deleted };
    },
    // The effects that add new changes (an AI result, latex_ai.js), positions in the
    // text after the transaction that carries them.
    effects(items, authors, deleted) {
      return [addEffect.of(items.map(withUid)), infoEffect.of({ authors, deleted })];
    },
    // The AI's inserted run a citation put at `pos` falls in or ends at (Refine & cite's
    // new wording, step 8c-2d): its change id, or "".
    aiInsertAt(pos) {
      const state = view.state.field(field);
      const item = state.items.find((i) => i.kind === "ins" && i.from < pos && pos <= i.to && (state.authors[changeId(state, i)] || "AI") === "AI");
      return item ? changeId(state, item) : "";
    },
    // Pending deletions placed between `from` and `to`, and the inserted runs there,
    // with their change ids: [{ item, id, latex }] / [{ item, id }] (step 8c-3: a
    // flagged citation's copy in the old wording of a rewrite still waiting).
    deletionsIn(from, to) {
      const state = view.state.field(field);
      return state.items.filter((i) => i.kind === "del" && i.at >= from && i.at <= to).map((item) => ({ item, id: changeId(state, item), latex: state.deleted[item.key]?.latex || "" }));
    },
    insertionsIn(from, to) {
      const state = view.state.field(field);
      return state.items.filter((i) => i.kind === "ins" && i.to >= from && i.from <= to).map((item) => ({ item, id: changeId(state, item) }));
    },
    // The effects that edit pending changes along with an edit of the text: `texts`
    // the deletions' new text by key, `drop` items removed, `add` items added
    // (positions in the text after the transaction).
    amend({ texts = {}, drop = [], add = [] }) {
      const state = view.state.field(field);
      const deleted = Object.fromEntries(Object.entries(texts).map(([key, latex]) => [key, { ...state.deleted[key], latex }]));
      const out = [infoEffect.of({ authors: {}, deleted })];
      if (drop.length) out.push(removeEffect.of(drop));
      // New uids: Undo removes these and adds back the dropped ones, in either order.
      if (add.length) out.push(addEffect.of(add.map(({ uid, ...item }) => withUid(item))));
      return out;
    },
    count: () => new Set(view.state.field(field).items.map((i) => changeId(view.state.field(field), i))).size,
    decide,
    // After an AI result: the cursor at its first change, the card shown there until
    // the cursor leaves it (the editor may not have the focus then).
    showFirst(ids) {
      const groups = ids.map(groupOf).filter(Boolean);
      if (!groups.length) return false;
      const from = Math.min(...groups.map((g) => g.from));
      view.dispatch({ selection: { anchor: from }, scrollIntoView: true });
      card.pin();
      return true;
    },
    // The change the cursor is in (Accept / Reject change, P2), or null.
    atCursor: changeAtCursor,
    show(ids) {
      const state = view.state.field(field);
      return select(state.items.filter((i) => ids.includes(changeId(state, i))));
    },
    // Review → Previous / Next change: the change before or after the cursor, going
    // round at either end; one change id at a time.
    goTo(direction) {
      const state = view.state.field(field);
      const groups = new Map();
      for (const item of state.items) {
        const id = changeId(state, item);
        if (!id) continue;
        const g = groups.get(id) || { from: Infinity, to: -Infinity };
        g.from = Math.min(g.from, start(item));
        g.to = Math.max(g.to, end(item));
        groups.set(id, g);
      }
      const list = [...groups.values()].sort((a, b) => a.from - b.from);
      if (!list.length) return false;
      const { from, to } = view.state.selection.main;
      const same = (g) => g.from === from && g.to === to;
      const next =
        direction > 0
          ? list.find((g) => g.from >= to && !same(g)) || list[0]
          : [...list].reverse().find((g) => g.to <= from && !same(g)) || list.at(-1);
      view.dispatch({ selection: { anchor: next.from, head: next.to }, scrollIntoView: true });
      view.focus();
      return true;
    },
  };
}
