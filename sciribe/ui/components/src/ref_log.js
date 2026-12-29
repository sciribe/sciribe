// Changes to the paper's references in the editors' Undo (steps 3a, 3b): a change is
// logged in the view it was made in, with what it did to the citations, as one step;
// Undo takes the entry out of the log and Redo puts it back, and Python follows the
// log (PLAN.md §3).
//
// An entry: { uid, ops: [{ before, after, index }] }, each op a reference as it was
// and as it became (CSL-JSON; null when it was added or removed) and its place.

// A transaction whose log entry Python made itself: not reported back to it.
export const OWN_LOG = "sciribeOwnLog";

let count = 0;
export const logEntry = (ops) => ({ uid: `${Date.now().toString(36)}-${++count}`, ops });

/** What Undo or Redo did to the log: the ops to take back, and those to do again. */
export function logDiff(before = [], after = []) {
  const was = new Set(before.map((e) => e.uid));
  const now = new Set(after.map((e) => e.uid));
  return {
    undo: before.filter((e) => !now.has(e.uid)).flatMap((e) => e.ops),
    redo: after.filter((e) => !was.has(e.uid)).flatMap((e) => e.ops),
  };
}

/**
 * The keys removed or renamed here and not back in the references, key → their op:
 * struck citations of them (Track changes) are still drawn with the names, and a
 * citation of one that comes back (a deletion rejected, Undo in the other view)
 * brings the reference back, or its old key when nothing cites the new one.
 */
export function goneItems(log, references) {
  const present = new Set(references.map((r) => r.id));
  const out = new Map();
  for (const e of log) {
    for (const op of e.ops) {
      if (op.before && !present.has(op.before.id) && op.after?.id !== op.before.id) out.set(op.before.id, op);
    }
  }
  return out;
}

/** The LaTeX view's log: a field, its effects, and their inverses for Undo. */
export function latexRefLog(CM) {
  const add = CM.StateEffect.define();
  const drop = CM.StateEffect.define();
  const clear = CM.StateEffect.define(); // another paper opened
  const field = CM.StateField.define({
    create: () => [],
    update(list, tr) {
      for (const e of tr.effects) {
        if (e.is(add)) list = [...list, e.value];
        else if (e.is(drop)) list = list.filter((x) => x.uid !== e.value.uid);
        else if (e.is(clear)) list = [];
      }
      return list;
    },
  });
  const inverted = CM.invertedEffects.of((tr) =>
    tr.effects.flatMap((e) => (e.is(add) ? [drop.of(e.value)] : e.is(drop) ? [add.of(e.value)] : [])),
  );
  return { field, add, clear, extension: [field, inverted] };
}
