// Where the paper cites each reference (PLAN.md §3, step 3a), in the Word view and in
// the LaTeX view's text: for the References tab (*Cited 3 times · Introduction,
// Methods*), for going to each citation, and for removing a reference with its
// citations. A citation pending deletion doesn't count; one pending insertion does.

import { parseCite } from "./citations.js";

import { tx } from "./text.js";
// A \cite command anywhere in LaTeX text (\nocite left out by parseCite).
const LATEX_CITE = /\\[A-Za-z]*cite[A-Za-z]*\*?\s*(?:\[[^\]\n]*\]\s*){0,2}\{[^}\n]*\}/g;
const LATEX_HEADING = /\\(section|subsection|subsubsection)\*?\s*(?:\[[^\]]*\]\s*)?\{([^}]*)\}/g;
const LEVELS = { section: 1, subsection: 2, subsubsection: 3 };

const deleted = (node) => node.marks.some((m) => m.type.name === "deletion");

function add(uses, key, where) {
  const use = (uses[key] ||= { count: 0, sections: [] });
  use.count += 1;
  if (where && !use.sections.includes(where)) use.sections.push(where);
}

/** { key: { count, sections } } for the Word view's document: each citation named by
 * the top-level section holding it, or the field (the abstract) it is in. */
export function usesInDoc(doc, fields = {}) {
  let top = Infinity;
  doc.forEach((node) => {
    if (node.type.name === "heading") top = Math.min(top, node.attrs.level);
  });
  const uses = {};
  let section = "";
  doc.forEach((block) => {
    const kind = block.type.name;
    if (kind === "heading" && block.attrs.level === top) section = block.textContent.trim();
    const where = fields[kind]?.name || (kind === "title" ? tx("editor.cite_uses.title") : kind === "abstract" ? tx("editor.cite_uses.abstract") : section);
    block.descendants((node) => {
      if (node.type.name !== "latexInline") return true;
      if (deleted(node)) return false;
      for (const key of new Set(parseCite(node.attrs.source)?.keys || [])) add(uses, key, where);
      return false;
    });
  });
  return uses;
}

/** The same from the LaTeX view's text (its body only). */
export function usesInLatex(text, fields = {}) {
  const begin = text.indexOf("\\begin{document}");
  if (begin < 0) return {};
  const body = text.slice(begin);
  const headings = [...body.matchAll(LATEX_HEADING)].map((m) => ({ at: m.index, level: LEVELS[m[1]], name: m[2].trim() }));
  const top = Math.min(...headings.map((h) => h.level), Infinity);
  const tops = headings.filter((h) => h.level === top);
  const abstract = [body.indexOf("\\begin{abstract}"), body.indexOf("\\end{abstract}")];
  const uses = {};
  for (const m of body.matchAll(LATEX_CITE)) {
    const parsed = parseCite(m[0]);
    if (!parsed) continue;
    let where = "";
    if (abstract[0] >= 0 && m.index > abstract[0] && m.index < abstract[1]) where = fields.abstract?.name || tx("editor.cite_uses.abstract");
    else for (const h of tops) if (h.at < m.index) where = h.name;
    for (const key of new Set(parsed.keys)) add(uses, key, where);
  }
  return uses;
}

const CITE_PARTS = /^(\\[A-Za-z]*cite[A-Za-z]*\*?\s*(?:\[[^\]]*\]\s*){0,2})\{([^}]*)\}$/;

/** A \cite's source without `key`: "" when it was the only one. */
export function withoutKey(source, key) {
  const m = CITE_PARTS.exec(source.trim());
  if (!m) return source;
  const keys = m[2].split(",").map((k) => k.trim()).filter((k) => k && k !== key);
  return keys.length ? `${m[1]}{${keys.join(",")}}` : "";
}

/** A \cite's source with keys renamed, renames: { old: new } (steps 3b, 5b); a key
 * once, if both were cited. Unchanged: the source as it was. */
export function withKeysRenamed(source, renames) {
  const m = CITE_PARTS.exec(source.trim());
  if (!m) return source;
  const before = m[2].split(",").map((k) => k.trim()).filter(Boolean);
  if (!before.some((k) => k in renames)) return source;
  const keys = [];
  for (const k of before) {
    const name = renames[k] ?? k;
    if (!keys.includes(name)) keys.push(name);
  }
  return `${m[1]}{${keys.join(",")}}`;
}

export const withKeyRenamed = (source, key, to) => withKeysRenamed(source, { [key]: to });

/** The Word view's chips citing `key`, in order: [{ pos, node }]; with `struck`, the
 * ones pending deletion too. */
export function chipsCiting(doc, key, struck = false) {
  const out = [];
  doc.descendants((node, pos) => {
    if (node.type.name !== "latexInline") return true;
    if ((struck || !deleted(node)) && parseCite(node.attrs.source)?.keys.includes(key)) out.push({ pos, node });
    return false;
  });
  return out;
}

/** The LaTeX view's \cite commands citing `key`: [{ from, to, source }]. */
export function latexCitesOf(text, key) {
  const begin = Math.max(0, text.indexOf("\\begin{document}"));
  const out = [];
  for (const m of text.slice(begin).matchAll(LATEX_CITE)) {
    if (parseCite(m[0])?.keys.includes(key)) out.push({ from: begin + m.index, to: begin + m.index + m[0].length, source: m[0] });
  }
  return out;
}

/** The LaTeX view's edits that rename keys in its citations, renames: { old: new }. */
export function latexRenaming(text, renames) {
  const begin = Math.max(0, text.indexOf("\\begin{document}"));
  const out = [];
  for (const m of text.slice(begin).matchAll(LATEX_CITE)) {
    const insert = withKeysRenamed(m[0], renames);
    if (insert !== m[0]) out.push({ from: begin + m.index, to: begin + m.index + m[0].length, insert });
  }
  return out;
}

/** The next one after `at`, else the first: going round them. */
export function nextAfter(ranges, at) {
  return ranges.find((r) => r.from > at) || ranges[0] || null;
}

/** The LaTeX view's edits that remove `key` from its citations: a citation of it alone
 * goes with the "~" or space before it. */
export function latexRemoval(text, key) {
  return latexCitesOf(text, key).map(({ from, to, source }) => {
    const rest = withoutKey(source, key);
    if (rest) return { from, to, insert: rest };
    const before = text[from - 1];
    return { from: before === "~" || before === " " ? from - 1 : from, to, insert: "" };
  });
}
