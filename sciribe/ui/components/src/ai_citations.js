// AI citations (PLAN.md §12 step 8c-1): a citation the AI puts in (Find citations'
// Insert; Refine & cite, 8c-2) is its own tracked change. Deciding on it decides its
// comment line too; a rejected one takes the reference its Insert added, when nothing
// else cites it (a reference-log entry, so Undo brings it back, ref_log.js); an
// accepted one joins the citation just before or after it: [1] [2] becomes [1, 2]. All
// in the step of the decision, so one Undo takes it back.

import { Extension } from "@tiptap/core";
import { Plugin, PluginKey } from "@tiptap/pm/state";
import { Mapping } from "@tiptap/pm/transform";
import { decideLines } from "./comments.js";
import { DECIDED } from "./tracked_changes.js";
import { NO_TRACK } from "./track_edits.js";
import { parseCite } from "./citations.js";
import { withKey } from "./cite_picker.js";
import { logEntry } from "./ref_log.js";

const keysOf = (source) => parseCite(source)?.keys || [];
const pendingMark = (node) => node.marks.some((m) => m.type.name === "insertion" || m.type.name === "deletion");
const isCite = (node) => node?.type.name === "latexInline" && !!parseCite(node.attrs.source);

// Whether `key` is still cited, outside text pending deletion.
function citedInDoc(doc, key) {
  let found = false;
  doc.descendants((node) => {
    if (found) return false;
    if (node.type.name !== "latexInline") return true;
    if (!node.marks.some((m) => m.type.name === "deletion") && keysOf(node.attrs.source).includes(key)) found = true;
    return false;
  });
  return found;
}

// The removals of the rejected lines' references, as reference-log ops.
function removals(dropped, references, cited) {
  const ops = [];
  for (const ref of dropped) {
    const index = references().findIndex((r) => r.id === ref.id);
    if (index < 0 || cited(ref.id) || ops.some((o) => o.before.id === ref.id)) continue;
    ops.push({ before: ref, after: null, index });
  }
  return ops;
}

// One accepted chip at `pos` joined to a settled citation beside it (a space between
// at most); the keys of the second go into the first.
function joinNeighbour(tr, pos) {
  const node = tr.doc.nodeAt(pos);
  if (!isCite(node) || pendingMark(node)) return;
  const $at = tr.doc.resolve(pos);
  const index = $at.index();
  const parent = $at.parent;
  const sibling = (i) => (i >= 0 && i < parent.childCount ? parent.child(i) : null);
  const space = (n) => n?.isText && n.text === " " && !pendingMark(n);
  const joinable = (n) => isCite(n) && !pendingMark(n);
  // Before it: "[1] [2]" or "[1][2]".
  let prev = sibling(index - 1);
  let gap = 0;
  if (space(prev)) {
    gap = 1;
    prev = sibling(index - 2);
  }
  if (joinable(prev)) {
    const start = pos - gap - prev.nodeSize;
    const source = keysOf(node.attrs.source).reduce((s, k) => withKey(s, k) || s, prev.attrs.source);
    tr.replaceWith(start, pos + node.nodeSize, prev.type.create({ ...prev.attrs, source }, null, prev.marks));
    return;
  }
  // After it.
  let next = sibling(index + 1);
  gap = 0;
  if (space(next)) {
    gap = 1;
    next = sibling(index + 2);
  }
  if (joinable(next)) {
    const end = pos + node.nodeSize + gap + next.nodeSize;
    const source = keysOf(next.attrs.source).reduce((s, k) => withKey(s, k) || s, node.attrs.source);
    tr.replaceWith(pos, end, node.type.create({ ...node.attrs, source }, null, node.marks));
  }
}

/** The Word view's: the decisions' consequences, appended to the deciding step. */
export function aiCitations({ references }) {
  return Extension.create({
    name: "aiCitations",
    addProseMirrorPlugins() {
      return [
        new Plugin({
          key: new PluginKey("sciribeAiCitations"),
          appendTransaction(trs, oldState, newState) {
            const accepted = new Set();
            const rejected = new Set();
            for (const t of trs) {
              const d = t.getMeta(DECIDED);
              if (d) for (const id of d.ids) (d.accept ? accepted : rejected).add(id);
            }
            if (!accepted.size && !rejected.size) return null;
            const tr = newState.tr;
            const { list, drop } = decideLines(newState.doc.attrs.comments || [], accepted, rejected);
            // The accepted chips, where they are now.
            const mapping = new Mapping();
            for (const t of trs) for (const m of t.mapping.maps) mapping.appendMap(m);
            const chips = [];
            oldState.doc.descendants((node, pos) => {
              if (node.type.name !== "latexInline") return true;
              if (node.marks.some((m) => m.type.name === "insertion" && accepted.has(m.attrs.changeId))) chips.push(mapping.map(pos, 1));
              return false;
            });
            for (const pos of chips.sort((a, b) => b - a)) joinNeighbour(tr, tr.mapping.map(pos, 1));
            if (list !== (newState.doc.attrs.comments || [])) tr.setDocAttribute("comments", list);
            const ops = removals(drop, references, (key) => citedInDoc(tr.doc, key));
            if (ops.length) tr.setDocAttribute("referenceLog", [...(tr.doc.attrs.referenceLog || []), logEntry(ops)]);
            if (!tr.docChanged) return null;
            return tr.setMeta(NO_TRACK, true);
          },
        }),
      ];
    },
  });
}

// --------------------------------------------------------------- the LaTeX view

const CITE_AT = /\\(?:no)?cite[a-zA-Z]*\*?(?:\[[^\]\n]*\])*\{([^}\n]*)\}/y;

/**
 * The LaTeX view's: for changes about to be decided (`items`: the inserted runs, each
 * { from, to }, of the accepted ones), the text changes that join each accepted
 * citation to the one just before it (`\cite{a}~\cite{b}` → `\cite{a,b}`), in the text
 * before the decision.
 */
export function latexJoins(text, items) {
  const out = [];
  for (const { from, to } of items) {
    CITE_AT.lastIndex = from + (text[from] === "~" || text[from] === " " ? 1 : 0);
    const mine = CITE_AT.exec(text);
    if (!mine || CITE_AT.lastIndex !== to) continue;
    const before = /\\(?:no)?cite[a-zA-Z]*\*?(?:\[[^\]\n]*\])*\{([^}\n]*)\}$/.exec(text.slice(Math.max(0, from - 300), from));
    if (!before) continue;
    const keys = before[1].split(",").map((k) => k.trim()).filter(Boolean);
    const add = mine[1].split(",").map((k) => k.trim()).filter((k) => k && !keys.includes(k));
    // The closing brace of the one before takes the keys; the new citation goes.
    out.push({ from: from - 1, to, insert: add.length ? `,${add.join(",")}}` : "}" });
  }
  return out;
}

/** Whether `key` is cited in LaTeX `text`. */
export function citedInLatex(text, key) {
  const re = /\\(?:no)?cite[a-zA-Z]*\*?(?:\[[^\]\n]*\])*\{([^}\n]*)\}/g;
  for (let m = re.exec(text); m; m = re.exec(text)) {
    if (m[1].split(",").map((k) => k.trim()).includes(key)) return true;
  }
  return false;
}

export { removals as referenceRemovals };
