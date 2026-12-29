// Inline LaTeX pieces in the Word view (step 10b-3): a command the Word view can't
// show as text (\cite{…}, \ref{…}, \footnote{…}) or inline maths ($…$, \(…\)), kept
// as written and shown as one unit. The same pattern as Python's (core/document/diff.py).

const PIECE = /\\[A-Za-z]+\*?(?:\[[^\]]*\]|\{(?:[^{}]|\{[^{}]*\})*\})*|\$[^$\s](?:[^$]*[^$\s])?\$|\\\(.+?\\\)/g;

// Text the AI wrote, cut into plain parts and pieces: [{ text, latex }].
export function splitPieces(text) {
  const out = [];
  let last = 0;
  for (const m of text.matchAll(PIECE)) {
    // "costs $5 and $10" is not maths: a $ piece must not be followed by a digit.
    if (m[0].startsWith("$") && /\d/.test(text[m.index + m[0].length] || "")) continue;
    if (m.index > last) out.push({ text: text.slice(last, m.index), latex: false });
    out.push({ text: m[0], latex: true });
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push({ text: text.slice(last), latex: false });
  return out;
}

// The nodes for such text, each with `marks`.
export function piecesToNodes(schema, text, marks) {
  return splitPieces(text).map((p) =>
    p.latex ? schema.nodes.latexInline.create({ source: p.text }, null, marks) : schema.text(p.text, marks),
  );
}

// Inline maths, for drawing with KaTeX: its TeX, or null for a command.
export function inlineMaths(source) {
  const m = /^\$([\s\S]+)\$$/.exec(source) || /^\\\(([\s\S]+)\\\)$/.exec(source);
  return m ? m[1] : null;
}
