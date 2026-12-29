// The interface text (Phase 8d): the editor's sentences come from Sciribe's text file
// (sciribe/assets/text/<language>.yaml), handed to the page as window.SCIRIBE_TEXT.

/** The text for `key`, its {placeholders} filled; a count's form chosen by `n`. */
export function tx(key, values = {}) {
  const all = (typeof window !== "undefined" && window.SCIRIBE_TEXT) || {};
  let text = all[key];
  if (text === undefined) {
    console.warn("Sciribe: no text for", key);
    return key;
  }
  if (typeof text === "object") text = values.n === 1 && "one" in text ? text.one : text.other;
  return String(text).replace(/\{(\w+)\}/g, (whole, name) =>
    name in values ? String(values[name]) : whole,
  );
}
