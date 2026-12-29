// A LaTeX block's pending changes (PLAN.md §2.4, step 10b): ranges in its source,
// which reads as if they were accepted: { kind: "insertion"|"deletion", id, author,
// from, to, text }. An insertion is source[from:to]; a deletion's `text` was removed
// at `from`. Python's model.SourceChange is the same.

// Where position `p` of a source goes once `edits` ([start, end, inserted length],
// in the old source, in order) are made. Each edit removes [start, end) or inserts at
// start. `after`: a position where text is inserted ends up after that text.
function mapThrough(edits, p, after) {
  let shift = 0;
  for (const [start, end, length] of edits) {
    if (p < start) break;
    if (start === end) {
      if (p > start || after) shift += length;
      continue;
    }
    if (p <= start) break;
    if (p < end) return start + shift; // inside removed text
    shift -= end - start;
  }
  return p + shift;
}

// The source and changes once `chosen` changes are accepted or rejected.
export function decideSource(source, changes, chosen, accept) {
  const rest = changes.filter((c) => !chosen.includes(c));
  if (accept) return { source, changes: rest };
  const edits = chosen
    .map((c) => (c.kind === "insertion" ? [c.from, c.to, 0, ""] : [c.from, c.from, c.text.length, c.text]))
    .sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  let out = source;
  for (const [start, end, , text] of [...edits].reverse()) out = out.slice(0, start) + text + out.slice(end);
  const spans = edits.map(([start, end, length]) => [start, end, length]);
  const moved = rest
    .map((c) => {
      const from = mapThrough(spans, c.from, c.kind === "insertion");
      const to = c.kind === "insertion" ? mapThrough(spans, c.to, false) : from;
      return { ...c, from, to };
    })
    .filter((c) => c.kind === "deletion" || c.to > c.from);
  return { source: out, changes: moved };
}


// The source edited to `next` (an equation typed in its box, step 4a-1): the one
// changed stretch found by the common start and end. With `who` ({ author, id }: Track
// changes on) the edit is tracked as in the text: typed text an insertion (joined to
// the author's insertion next to it), removed text a deletion, except text that was a
// pending insertion, which just goes. Without it the pending changes only move.
export function editSource(source, changes, next, who = null) {
  let start = 0;
  while (start < source.length && start < next.length && source[start] === next[start]) start++;
  let tail = 0;
  while (tail < source.length - start && tail < next.length - start && source[source.length - 1 - tail] === next[next.length - 1 - tail]) tail++;
  const end = source.length - tail;
  const typed = next.slice(start, next.length - tail);
  if (start === end && !typed) return { source, changes };
  const edits = [...(end > start ? [[start, end, 0]] : []), ...(typed ? [[start, start, typed.length]] : [])];
  const inserted = (i) => changes.some((c) => c.kind === "insertion" && c.from <= i && i < c.to);
  let removedText = "";
  for (let i = start; i < end; i++) if (!inserted(i)) removedText += source[i];
  // Existing changes moved through the edit; deletions at its place stay there.
  let moved = changes
    .map((c) => {
      if (c.kind === "deletion") {
        const at = c.from <= start ? c.from : c.from >= end ? c.from - (end - start) + typed.length : start;
        return { ...c, from: at, to: at, edge: c.from === end ? "after" : c.from === start ? "before" : null };
      }
      return { ...c, from: mapThrough(edits, c.from, false), to: mapThrough(edits, c.to, false) };
    })
    .filter((c) => c.kind === "deletion" || c.to > c.from);
  if (who) {
    const { author } = who;
    if (removedText) {
      // Backspace runs join the author's deletion just after; Delete runs the one before.
      const near = moved.find((c) => c.kind === "deletion" && c.author === author && c.from === start && c.edge);
      if (near) near.text = near.edge === "after" ? removedText + near.text : near.text + removedText;
      else moved.push({ kind: "deletion", id: who.id, author, from: start, to: start, text: removedText });
    }
    if (typed) {
      const own = moved.find((c) => c.kind === "insertion" && c.author === author && c.from <= start && c.to >= start);
      if (own) own.to = Math.max(own.to, start + typed.length);
      else moved.push({ kind: "insertion", id: who.id, author, from: start, to: start + typed.length });
    }
    // An author's insertions that now touch are one.
    moved.sort((a, b) => a.from - b.from || (a.kind === "deletion" ? -1 : 1));
    const joined = [];
    for (const c of moved) {
      const prev = joined.findLast((p) => p.kind === "insertion" && c.kind === "insertion" && p.id === c.id && p.to >= c.from);
      if (prev) prev.to = Math.max(prev.to, c.to);
      else joined.push(c);
    }
    moved = joined;
  } else {
    // Untracked typing inside an insertion (not at its edge) grows it.
    for (const c of moved) if (c.kind === "insertion" && c.from < start && c.to > start && typed) c.to = Math.max(c.to, start + typed.length);
  }
  return { source: next, changes: moved.map(({ edge, ...c }) => c) };
}

// Whether the block's pending insertions cover all of its source (bar spaces): new as
// a whole.
export function wholeInsertion({ source, changes = [] }) {
  if (!changes.length || changes.some((c) => c.kind !== "insertion")) return false;
  for (let i = 0; i < source.length; i++) {
    if (/\s/.test(source[i])) continue;
    if (!changes.some((c) => c.from <= i && i < c.to)) return false;
  }
  return true;
}
