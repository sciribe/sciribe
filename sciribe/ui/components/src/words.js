// Counting the words of a field or a section (PLAN.md §2.4): the opening fields' AI
// actions and the abstract's word count in its tag.

const segmenter = typeof Intl !== "undefined" && Intl.Segmenter ? new Intl.Segmenter(undefined, { granularity: "word" }) : null;

export function countWords(text) {
  if (!text) return 0;
  if (segmenter) {
    let n = 0;
    for (const s of segmenter.segment(text)) if (s.isWordLike) n++;
    return n;
  }
  return text.split(/\s+/).filter(Boolean).length;
}

const isLabel = (node) => node.marks.some((m) => m.type.name === "fieldLabel");
export const changeMark = (node, kind, id) => node.marks.some((m) => m.type.name === kind && (id === undefined || m.attrs.changeId === id));

// The field's text as it reads with the suggestion `id` rejected (its insertions left
// out, its deletions read), without the label and other pending deletions.
export function fieldText(node, id = null) {
  let text = "";
  node.descendants((child) => {
    if (child.isTextblock && text) text += "\n";
    if (!child.isText || isLabel(child)) return true;
    if (id && changeMark(child, "insertion", id)) return true;
    if (changeMark(child, "deletion") && !(id && changeMark(child, "deletion", id))) return true;
    text += child.text;
    return true;
  });
  return text.trim();
}
