import { tx } from "./text.js";
// An algorithm's steps as rows (Phase 5 step 4c-3a): the step editor's model. Each line
// of the steps is a row: its command (State, If, EndIf…), its condition or text, its
// comment. Written back as the same LaTeX; a row not changed keeps its line as written.
// Steps the rows can't show (algorithm2e, procedures, two steps on a line…) give a
// reason instead, and the box edits them as LaTeX.

// Per command: [keyword before, keyword after, role, has a condition, has text, numbered].
// role: "open" starts a block, "mid" splits it (else), "end" closes it, "" a step.
const SPEC = {
  State: ["", "", "", false, true, true],
  Statex: ["", "", "", false, true, false],
  Return: ["return", "", "", false, true, true], // \State \Return …
  Require: ["Require:", "", "", false, true, false],
  Ensure: ["Ensure:", "", "", false, true, false],
  If: ["if", "then", "open", true, false, true],
  ElsIf: ["else if", "then", "mid", true, false, true],
  Else: ["else", "", "mid", false, false, true],
  EndIf: ["end if", "", "end", false, false, true],
  For: ["for", "do", "open", true, false, true],
  ForAll: ["for all", "do", "open", true, false, true],
  EndFor: ["end for", "", "end", false, false, true],
  While: ["while", "do", "open", true, false, true],
  EndWhile: ["end while", "", "end", false, false, true],
  Repeat: ["repeat", "", "open", false, false, true],
  Until: ["until", "", "end", true, false, true],
  Loop: ["loop", "", "open", false, false, true],
  EndLoop: ["end loop", "", "end", false, false, true],
};
// The older algorithmic package: the same in capitals (\RETURN is a step of its own).
const OLD_NAMES = {
  STATE: "State", RETURN: "Return", REQUIRE: "Require", ENSURE: "Ensure", IF: "If", ELSIF: "ElsIf", ELSE: "Else",
  ENDIF: "EndIf", FOR: "For", FORALL: "ForAll", ENDFOR: "EndFor", WHILE: "While", ENDWHILE: "EndWhile",
  REPEAT: "Repeat", UNTIL: "Until", LOOP: "Loop", ENDLOOP: "EndLoop",
};
const ENDS = { If: "EndIf", For: "EndFor", ForAll: "EndFor", While: "EndWhile", Repeat: "Until", Loop: "EndLoop" };
const MIDS = { If: ["ElsIf", "Else"] };
const ALL = [...Object.keys(SPEC), ...Object.keys(OLD_NAMES), "Comment", "COMMENT", "Procedure", "Function", "PROCEDURE", "FUNCTION"];
const ANY_STEP = new RegExp(`\\\\(${ALL.filter((n) => !/^(Return|Comment|COMMENT)$/.test(n)).join("|")})(?![A-Za-z])`);

export const rowSpec = (row) => {
  const [before, after, role, cond, text, numbered] = SPEC[row.kind];
  return { before, after, role, cond, text, numbered };
};

// A {…} group from its opening brace: the index after its "}", or -1.
function groupEnd(text, open) {
  let depth = 0;
  for (let i = open; i < text.length; i++) {
    if (text[i] === "\\") i++;
    else if (text[i] === "{") depth++;
    else if (text[i] === "}" && --depth === 0) return i + 1;
  }
  return -1;
}

/** The steps as rows, { rows, old } (old: written for algorithmic), or { why }. */
export function parseSteps(steps) {
  const rows = [];
  let old = null;
  let lead = "";
  for (const raw of steps.split("\n")) {
    const line = raw.trim();
    if (!line) {
      lead += `${raw}\n`;
      continue;
    }
    if (line.startsWith("%")) return { why: tx("editor.algorithm_steps.it_has_latex_comment_lines") };
    const m = /^\\([A-Za-z]+)/.exec(line);
    let name = m?.[1];
    if (!name || !(SPEC[name] || OLD_NAMES[name])) {
      if (/^(Procedure|Function|PROCEDURE|FUNCTION|EndProcedure|EndFunction)$/.test(name || "")) return { why: tx("editor.algorithm_steps.it_has_a_procedure_or") };
      return { why: `a line starts with ${name ? `\\${name}` : `“${line.slice(0, 20)}”`}, not a step` };
    }
    const isOld = !SPEC[name];
    if (old === null) old = isOld;
    else if (old !== isOld) return { why: tx("editor.algorithm_steps.it_mixes_two_styles_of") };
    let rest = line.slice(m[0].length);
    if (isOld) name = OLD_NAMES[name];
    else if (name === "Return") return { why: "\\Return is outside a \\State" };
    if (name === "State" && /^\s*\\Return(?![A-Za-z])/.test(rest)) {
      name = "Return";
      rest = rest.replace(/^\s*\\Return/, "");
    }
    const spec = SPEC[name];
    let cond = "";
    if (spec[3]) {
      const open = /^\s*\{/.exec(rest);
      const end = open ? groupEnd(rest, open[0].length - 1) : -1;
      if (end < 0) return { why: `\\${m[1]} has no {condition}` };
      cond = rest.slice(open[0].length, end - 1);
      rest = rest.slice(end);
    }
    // Its comment: \Comment{…} at the end.
    let comment = null;
    const c = /\\(Comment|COMMENT)\s*\{/.exec(rest);
    if (c) {
      const end = groupEnd(rest, c.index + c[0].length - 1);
      if (end < 0 || rest.slice(end).trim()) return { why: tx("editor.algorithm_steps.a_comment_isn_t_at") };
      comment = rest.slice(c.index + c[0].length, end - 1);
      rest = rest.slice(0, c.index);
    }
    const text = rest.trim();
    if (text && !spec[4]) return { why: `there is more after \\${m[1]} on its line` };
    if (ANY_STEP.test(text) || ANY_STEP.test(cond)) return { why: tx("editor.algorithm_steps.a_line_holds_two_steps") };
    rows.push({ kind: name, cond, text, comment: comment ?? "", raw, lead, dirty: false });
    lead = "";
  }
  // The blocks close as they open.
  const stack = [];
  for (const row of rows) {
    const role = SPEC[row.kind][2];
    if (role === "open") stack.push(row.kind);
    else if (role === "mid" && !(MIDS[stack.at(-1)] || []).includes(row.kind)) return { why: `\\${row.kind} is outside its block` };
    else if (role === "end" && ENDS[stack.pop()] !== row.kind) return { why: tx("editor.algorithm_steps.its_blocks_don_t_close") };
  }
  if (stack.length) return { why: tx("editor.algorithm_steps.a_block_isn_t_closed") };
  return { rows, old: Boolean(old), tail: lead };
}

/** Each row's depth: its indent level. */
export function depths(rows) {
  let d = 0;
  return rows.map((row) => {
    const role = SPEC[row.kind][2];
    if (role === "end" || role === "mid") d = Math.max(0, d - 1);
    const here = d;
    if (role === "open" || role === "mid") d += 1;
    return here;
  });
}

const OLD_OF = Object.fromEntries(Object.entries(OLD_NAMES).map(([o, n]) => [n, o]));

/** The rows as the steps' LaTeX: rows not changed as they were written. */
export function writeSteps(rows, old, tail = "") {
  const ds = depths(rows);
  const lines = rows.map((row, i) => {
    if (!row.dirty) return row.lead + row.raw;
    const spec = SPEC[row.kind];
    let line;
    if (row.kind === "Return" && !old) line = "\\State \\Return";
    else line = `\\${old ? OLD_OF[row.kind] || row.kind.toUpperCase() : row.kind}`;
    if (spec[3]) line += `{${row.cond}}`;
    if (spec[4] && row.text.trim()) line += ` ${row.text.trim()}`;
    if (row.comment.trim()) line += ` \\${old ? "COMMENT" : "Comment"}{${row.comment.trim()}}`;
    return row.lead + "  ".repeat(ds[i]) + line;
  });
  return (lines.join("\n") + (tail ? `\n${tail}` : "")).replace(/\s+$/, "");
}

const touch = (row) => ({ ...row, dirty: true });

/** A new step row. */
export const newRow = (kind = "State") => ({ kind, cond: "", text: "", comment: "", raw: "", lead: "", dirty: true });

// The last row of the block that `i` opens (i itself for a step).
export function blockEnd(rows, i) {
  if (SPEC[rows[i].kind][2] !== "open") return i;
  let depth = 0;
  for (let k = i; k < rows.length; k++) {
    const role = SPEC[rows[k].kind][2];
    if (role === "open") depth++;
    else if (role === "end" && --depth === 0) return k;
  }
  return rows.length - 1;
}

// Rows from..to moved to `at` (an index in the rows without them); those moved rewritten.
function moved(rows, from, to, at) {
  const part = rows.slice(from, to + 1).map(touch);
  const rest = [...rows.slice(0, from), ...rows.slice(to + 1)];
  return [...rest.slice(0, at), ...part, ...rest.slice(at)];
}

/** Tab: the step (or block) at `i` into the block just above it, at its end.
 *  Returns { rows, index } or null. */
export function indentRow(rows, i) {
  const role = SPEC[rows[i].kind][2];
  if (role === "mid" || role === "end" || i === 0) return null;
  if (SPEC[rows[i - 1].kind][2] !== "end") return null;
  const to = blockEnd(rows, i);
  return { rows: moved(rows, i, to, i - 1), index: i - 1 };
}

/** Shift+Tab: the step (or block) at `i` out of its block, just after it. */
export function outdentRow(rows, i) {
  const role = SPEC[rows[i].kind][2];
  if (role === "mid" || role === "end") return null;
  const ds = depths(rows);
  if (ds[i] === 0) return null;
  // The block it is in: the nearest row above, one level out, that opens it.
  let opener = i - 1;
  while (opener >= 0 && !(ds[opener] === ds[i] - 1 && SPEC[rows[opener].kind][2] === "open")) opener--;
  if (opener < 0) return null;
  const end = blockEnd(rows, opener);
  const to = blockEnd(rows, i);
  const at = end - (to - i + 1) + 1;
  return { rows: moved(rows, i, to, at), index: at };
}

/** Backspace in an empty row: a step goes; a block's opening (and its else, its end)
 *  goes, its steps staying a level out; an else goes, its steps joining the branch
 *  above. Ends stay. Returns the rows or null. */
export function removeRow(rows, i) {
  const role = SPEC[rows[i].kind][2];
  if (role === "end") return null;
  const end = role === "open" ? blockEnd(rows, i) : i;
  const ds = depths(rows);
  const out = [];
  let lead = ""; // blank lines before a row that goes stay, before the next
  rows.forEach((r, k) => {
    // A block's own else lines go with it.
    const gone = k === i || (role === "open" && (k === end || (k > i && k < end && ds[k] === ds[i] && SPEC[r.kind][2] === "mid")));
    if (gone) {
      lead += r.lead;
      return;
    }
    const moves = role === "open" ? k > i && k < end : role === "mid" && k > i && ds[k] > ds[i];
    out.push({ ...(moves ? touch(r) : r), lead: lead + r.lead });
    lead = "";
  });
  return out;
}

/** The row's line in the written steps (for the step buttons). */
export function lineOfRow(rows, i) {
  let line = 0;
  for (let k = 0; k <= i; k++) line += (rows[k].lead.match(/\n/g)?.length || 0) + (k < i ? 1 : 0);
  return line;
}

/** The row holding line `n` of the steps (blank lines belong to the row after). */
export function rowOfLine(rows, n) {
  let line = 0;
  for (let k = 0; k < rows.length; k++) {
    line += rows[k].lead.match(/\n/g)?.length || 0;
    if (line >= n) return k;
    line += 1;
  }
  return rows.length - 1;
}
