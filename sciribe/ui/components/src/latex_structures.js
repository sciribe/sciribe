// Algorithms and theorem-like environments drawn as in the paper (PLAN.md step
// 10b-2b), for latex_render.js. They are read loosely: what isn't understood inside
// them is shown as an inline LaTeX chip; a block that can't be read at all is left to
// the source card (null).

import katex from "katex";
import { styleKatex } from "./ai_answer.js";
import { inlineMaths, splitPieces } from "./latex_pieces.js";
import { renderInlineLatex } from "./latex_render.js";

const element = (tag, className, text) => {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text) el.textContent = text;
  return el;
};

// --- Reading -----------------------------------------------------------------------

// The {group} starting at `i` (text[i] === "{"): [inside, index after it], or null.
function group(text, i) {
  if (text[i] !== "{") return null;
  let depth = 0;
  for (let k = i; k < text.length; k++) {
    const ch = text[k];
    if (ch === "\\") {
      k++;
      continue;
    }
    if (ch === "{") depth++;
    else if (ch === "}" && --depth === 0) return [text.slice(i + 1, k), k + 1];
  }
  return null;
}

// The [options] and {arguments} written right after a command, from `i`.
function readArgs(text, i, count = Infinity) {
  const args = [];
  const options = [];
  while (i < text.length && args.length < count) {
    let k = i;
    while (/\s/.test(text[k] || "") && text[k] !== "\n") k++;
    if (text[k] === "[" && !args.length) {
      const close = text.indexOf("]", k);
      if (close < 0) break;
      options.push(text.slice(k + 1, close));
      i = close + 1;
      continue;
    }
    const g = group(text, k);
    if (!g) break;
    args.push(g[0]);
    i = g[1];
  }
  return { args, options, end: i };
}

// A command's argument anywhere in the text (\caption{…}), and the text without it.
function takeCommand(text, name) {
  const at = text.search(new RegExp(`\\\\${name}\\*?(?![A-Za-z])`));
  if (at < 0) return [null, text];
  const start = text.indexOf(name, at) + name.length;
  const { args, end } = readArgs(text, text[start] === "*" ? start + 1 : start, 1);
  if (!args.length) return [null, text];
  return [args[0], text.slice(0, at) + text.slice(end)];
}

function takeAll(text, name) {
  const found = [];
  let value;
  while (([value, text] = takeCommand(text, name)) && value !== null) found.push(value);
  return [found, text];
}

// --- Inline text ---------------------------------------------------------------------

const FORMAT = {
  textbf: "b",
  bf: "b",
  emph: "i",
  textit: "i",
  textsl: "i",
  texttt: "code",
  textrm: "span",
  textsf: "span",
  underline: "u",
  uline: "u",
  sout: "s",
  textsc: "sc-smallcaps",
  mbox: "span",
  text: "span",
};

// Words the algorithm packages print (\Return, \AND…), and other inline helpers.
const bold = (word) => () => element("b", "", word);
export const ALGORITHM_WORDS = {
  Return: bold("return"),
  RETURN: bold("return"),
  KwRet: (args, inline) => [element("b", "", "return "), ...inline(args[0] || "")],
  To: bold("to"),
  TO: bold("to"),
  AND: bold("and"),
  OR: bold("or"),
  NOT: bold("not"),
  XOR: bold("xor"),
  True: bold("true"),
  TRUE: bold("true"),
  False: bold("false"),
  FALSE: bold("false"),
  Nil: bold("nil"),
  Call: (args, inline) => [element("span", "sc-smallcaps", args[0] || ""), "(", ...inline(args[1] || ""), ")"],
  Comment: (args, inline) => {
    const c = element("span", "sc-alg-comment", "▷ ");
    c.append(...inline(args[0] || ""));
    return c;
  },
  COMMENT: (args, inline) => ALGORITHM_WORDS.Comment(args, inline),
  tcp: (args, inline) => ALGORITHM_WORDS.Comment(args, inline),
  tcc: (args, inline) => ALGORITHM_WORDS.Comment(args, inline),
};

// Text as it reads in the paper: escapes and quotes, ~ as a non-breaking space.
function plain(text) {
  return text
    .replace(/\\\\(\[[^\]]*\])?/g, " ")
    .replace(/\\([%_&#${}])/g, "$1")
    .replace(/\\[,;:!]/g, " ")
    .replace(/~/g, " ")
    .replace(/``/g, "“")
    .replace(/''/g, "”")
    .replace(/---/g, "—")
    .replace(/--/g, "–")
    .replace(/[{}]/g, "")
    .replace(/\s+/g, " ");
}

// Inline LaTeX as nodes: maths typeset, bold and italic and the like applied, `words`
// drawn by their function, \label dropped, anything else as a chip.
export function inlineNodes(text, words = {}) {
  const out = [];
  const inline = (t) => inlineNodes(t, words);
  for (const part of splitPieces(text)) {
    if (!part.latex) {
      out.push(document.createTextNode(plain(part.text)));
      continue;
    }
    const source = part.text;
    if (inlineMaths(source) !== null) {
      out.push(renderInlineLatex(source));
      continue;
    }
    const m = /^\\([A-Za-z]+)\*?/.exec(source);
    const name = m[1];
    const { args } = readArgs(source, m[0].length);
    if (name === "label") continue;
    if (FORMAT[name] && args.length === 1) {
      const tag = FORMAT[name];
      const el = tag === "sc-smallcaps" ? element("span", "sc-smallcaps") : element(tag);
      el.append(...inline(args[0]));
      out.push(el);
      continue;
    }
    if (words[name]) {
      const made = words[name](args, inline);
      out.push(...(Array.isArray(made) ? made : [made]));
      continue;
    }
    out.push(renderInlineLatex(source));
  }
  return out;
}

// --- Algorithms ------------------------------------------------------------------------

// algorithmicx (algpseudocode) and the older algorithmic: each statement starts with
// one of these. [words before, words after, arguments, indent change before, after].
const STATEMENTS = {
  State: ["", "", 0, 0, 0],
  Statex: ["", "", 0, 0, 0],
  If: ["if", "then", 1, 0, 1],
  ElsIf: ["else if", "then", 1, -1, 1],
  Else: ["else", "", 0, -1, 1],
  EndIf: ["end if", "", 0, -1, 0],
  For: ["for", "do", 1, 0, 1],
  ForAll: ["for all", "do", 1, 0, 1],
  EndFor: ["end for", "", 0, -1, 0],
  While: ["while", "do", 1, 0, 1],
  EndWhile: ["end while", "", 0, -1, 0],
  Repeat: ["repeat", "", 0, 0, 1],
  Until: ["until", "", 1, -1, 0],
  Loop: ["loop", "", 0, 0, 1],
  EndLoop: ["end loop", "", 0, -1, 0],
  Function: ["function", "", 2, 0, 1],
  EndFunction: ["end function", "", 0, -1, 0],
  Procedure: ["procedure", "", 2, 0, 1],
  EndProcedure: ["end procedure", "", 0, -1, 0],
  Require: ["Require:", "", 0, 0, 0],
  Ensure: ["Ensure:", "", 0, 0, 0],
  Input: ["Input:", "", 0, 0, 0],
  Output: ["Output:", "", 0, 0, 0],
  STATE: ["", "", 0, 0, 0],
  STATEX: ["", "", 0, 0, 0],
  IF: ["if", "then", 1, 0, 1],
  ELSIF: ["else if", "then", 1, -1, 1],
  ELSE: ["else", "", 0, -1, 1],
  ENDIF: ["end if", "", 0, -1, 0],
  FOR: ["for", "do", 1, 0, 1],
  FORALL: ["for all", "do", 1, 0, 1],
  ENDFOR: ["end for", "", 0, -1, 0],
  WHILE: ["while", "do", 1, 0, 1],
  ENDWHILE: ["end while", "", 0, -1, 0],
  REPEAT: ["repeat", "", 0, 0, 1],
  UNTIL: ["until", "", 1, -1, 0],
  LOOP: ["loop", "", 0, 0, 1],
  ENDLOOP: ["end loop", "", 0, -1, 0],
  REQUIRE: ["Require:", "", 0, 0, 0],
  ENSURE: ["Ensure:", "", 0, 0, 0],
  RETURN: ["return", "", 0, 0, 0],
  PRINT: ["print", "", 0, 0, 0],
};
const UNNUMBERED = new Set(["Statex", "STATEX", "Require", "Ensure", "Input", "Output", "REQUIRE", "ENSURE"]);
const STATEMENT = new RegExp(`\\\\(${Object.keys(STATEMENTS).join("|")})(?![A-Za-z])`, "g");

// Lines: { indent, numbered, nodes }.
function algorithmicLines(body) {
  const lines = [];
  const found = [...body.matchAll(STATEMENT)];
  let indent = 0;
  found.forEach((m, n) => {
    const name = m[1];
    const [before, after, count, down, up] = STATEMENTS[name];
    const end = n + 1 < found.length ? found[n + 1].index : body.length;
    const { args, end: argsEnd } = readArgs(body, m.index + m[0].length, count);
    const rest = body.slice(count ? argsEnd : m.index + m[0].length, end);
    indent = Math.max(0, indent + down);
    const nodes = [];
    const word = (w) => w && nodes.push(element("b", "", w), " ");
    const inline = (t) => inlineNodes(t, ALGORITHM_WORDS);
    if (name === "Function" || name === "Procedure") {
      word(before);
      nodes.push(element("span", "sc-smallcaps", args[0] || ""), "(", ...inline(args[1] || ""), ")");
    } else {
      word(before);
      if (count) nodes.push(...inline(args[0] || ""), " ");
      if (after) word(after);
    }
    nodes.push(...inline(rest.trim()));
    lines.push({ indent, numbered: !UNNUMBERED.has(name), nodes });
    indent += up;
  });
  return lines;
}

// algorithm2e: statements end with \; and blocks are arguments (\If{c}{…}).
const SETUP = /\\(SetAlgoLined|SetAlgoNoLine|SetAlgoVlined|DontPrintSemicolon|PrintSemicolon|LinesNumbered|LinesNotNumbered|SetAlgoNoEnd|Indp|Indm|SetKwInOut\{[^}]*\}\{[^}]*\}|SetKwInput\{[^}]*\}\{[^}]*\}|SetKwFunction\{[^}]*\}\{[^}]*\}|SetKw\w*\{[^}]*\}\{[^}]*\})/g;
const KW_INPUT = { KwIn: "Input:", KwOut: "Output:", KwData: "Data:", KwResult: "Result:", KwInput: "Input:", KwOutput: "Output:" };
const BLOCKS = {
  If: ["if", "then", 2],
  uIf: ["if", "then", 2],
  ElseIf: ["else if", "then", 2],
  uElseIf: ["else if", "then", 2],
  Else: ["else", "", 1],
  uElse: ["else", "", 1],
  eIf: ["if", "then", 3],
  For: ["for", "do", 2],
  ForEach: ["foreach", "do", 2],
  ForAll: ["forall", "do", 2],
  While: ["while", "do", 2],
  Repeat: ["repeat", "", 2],
};

function algorithm2eLines(text, indent = 0, lines = []) {
  const inline = (t) => inlineNodes(t, ALGORITHM_WORDS);
  let i = 0;
  while (i < text.length) {
    while (/\s/.test(text[i] || "")) i++;
    if (i >= text.length) break;
    const m = /^\\([A-Za-z]+)/.exec(text.slice(i));
    const name = m?.[1];
    if (name === "BlankLine") {
      lines.push({ indent, numbered: false, nodes: [] });
      i += m[0].length;
      continue;
    }
    if (name && KW_INPUT[name]) {
      const { args, end } = readArgs(text, i + m[0].length, 1);
      lines.push({ indent, numbered: false, nodes: [element("b", "", KW_INPUT[name]), " ", ...inline(args[0] || "")] });
      i = end;
      continue;
    }
    if (name && BLOCKS[name]) {
      const [before, after, count] = BLOCKS[name];
      const { args, end } = readArgs(text, i + m[0].length, count);
      const word = (w) => element("b", "", w);
      if (name === "Repeat") {
        // \Repeat{condition}{body}
        lines.push({ indent, numbered: true, nodes: [word("repeat")] });
        algorithm2eLines(args[1] || "", indent + 1, lines);
        lines.push({ indent, numbered: true, nodes: [word("until"), " ", ...inline(args[0] || "")] });
      } else {
        const head = [word(before)];
        if (count > 1) head.push(" ", ...inline(args[0] || ""));
        if (after) head.push(" ", word(after));
        lines.push({ indent, numbered: true, nodes: head });
        algorithm2eLines(args[count > 1 ? 1 : 0] || "", indent + 1, lines);
        if (name === "eIf") {
          lines.push({ indent, numbered: true, nodes: [word("else")] });
          algorithm2eLines(args[2] || "", indent + 1, lines);
        }
        if (!name.startsWith("u")) lines.push({ indent, numbered: true, nodes: [word("end")] });
      }
      i = end;
      continue;
    }
    // A statement: up to \; (outside braces), or the end.
    let depth = 0;
    let k = i;
    for (; k < text.length; k++) {
      if (text[k] === "\\" && text[k + 1] === ";" && depth === 0) break;
      if (text[k] === "\\") {
        k++;
        continue;
      }
      if (text[k] === "{") depth++;
      else if (text[k] === "}") depth--;
    }
    const statement = text.slice(i, k).trim();
    if (statement) lines.push({ indent, numbered: true, nodes: inline(statement) });
    i = k + 2;
  }
  return lines;
}

const ALGORITHM = /^\\begin\{(algorithm\*?|algorithm2e)\}(?:\[[^\]]*\])?([\s\S]*)\\end\{\1\}$/;
const ALGORITHMIC = /\\begin\{algorithmic\}(?:\[(\d*)\])?([\s\S]*?)\\end\{algorithmic\}/;

export function renderAlgorithm(text) {
  let inside;
  const env = ALGORITHM.exec(text);
  if (env) inside = env[2];
  else if (text.startsWith("\\begin{algorithmic}")) inside = text;
  else return null;
  let caption;
  let labels;
  [caption, inside] = takeCommand(inside, "caption");
  [labels, inside] = takeAll(inside, "label");
  inside = inside.replace(/\\(centering|small|footnotesize|scriptsize)\b/g, "");
  let lines;
  let numbered;
  const algorithmic = ALGORITHMIC.exec(inside);
  if (algorithmic) {
    lines = algorithmicLines(algorithmic[2]);
    numbered = algorithmic[1] !== undefined && algorithmic[1] !== "" && Number(algorithmic[1]) > 0;
  } else {
    numbered = /\\LinesNumbered\b/.test(inside);
    lines = algorithm2eLines(inside.replace(SETUP, ""));
  }
  if (!lines.length) return null;
  const box = element("div", "sc-render-algorithm");
  const head = element("div", "sc-alg-head");
  // Its number counted in page order, as the PDF's (CSS counter sc-alg, step 4c-1).
  const name = element("b", "", "Algorithm");
  name.append(element("span", "sc-algno"));
  head.append(name);
  if (caption) head.append(" ", ...inlineNodes(caption));
  if (labels.length) head.append(element("span", "sc-render-label", labels.join(", ")));
  box.append(head);
  const list = element("div", "sc-alg-lines");
  let count = 0;
  for (const line of lines) {
    const row = element("div", "sc-alg-line");
    const number = element("span", "sc-alg-number", numbered && line.numbered ? `${++count}:` : "");
    const body = element("span", "sc-alg-body");
    body.style.paddingLeft = `${line.indent * 1.4}em`;
    body.append(...line.nodes);
    row.append(number, body);
    list.append(row);
  }
  box.append(list);
  return { node: box, what: "Algorithm" };
}

// --- Theorems ------------------------------------------------------------------------

// Names of the usual environments and their short forms; the style says how the
// paper sets them (amsthm's plain, definition and remark styles).
export const THEOREMS = {
  theorem: ["Theorem", "plain"],
  thm: ["Theorem", "plain"],
  lemma: ["Lemma", "plain"],
  lem: ["Lemma", "plain"],
  proposition: ["Proposition", "plain"],
  prop: ["Proposition", "plain"],
  corollary: ["Corollary", "plain"],
  cor: ["Corollary", "plain"],
  claim: ["Claim", "plain"],
  conjecture: ["Conjecture", "plain"],
  conj: ["Conjecture", "plain"],
  observation: ["Observation", "plain"],
  definition: ["Definition", "definition"],
  defn: ["Definition", "definition"],
  dfn: ["Definition", "definition"],
  def: ["Definition", "definition"],
  assumption: ["Assumption", "definition"],
  example: ["Example", "definition"],
  ex: ["Example", "definition"],
  problem: ["Problem", "definition"],
  remark: ["Remark", "remark"],
  rem: ["Remark", "remark"],
  note: ["Note", "remark"],
  proof: ["Proof", "proof"],
  IEEEproof: ["Proof", "proof"],
};
const THEOREM = /^\\begin\{([A-Za-z]+)(\*?)\}([\s\S]*)\\end\{\1\2\}$/;
const DISPLAY = /\\\[([\s\S]*?)\\\]|\$\$([\s\S]*?)\$\$|\\begin\{(equation|align|gather|multline)(\*?)\}([\s\S]*?)\\end\{\3\4\}/g;
const LIST = /\\begin\{(itemize|enumerate)\}([\s\S]*?)\\end\{\1\}/g;

function displayMaths(tex, env) {
  const body = tex.replace(/\\label\{[^}]*\}|\\nonumber\b|\\notag\b/g, "");
  const wrapped = env && env !== "equation" ? `\\begin{${env === "multline" ? "gather" : env}*}${body}\\end{${env === "multline" ? "gather" : env}*}` : body;
  const div = element("div", "sc-render-math-body");
  div.innerHTML = katex.renderToString(wrapped.trim(), { displayMode: true, throwOnError: true, output: "html" });
  styleKatex();
  return div;
}

// A paragraph of a theorem's body: text, display maths and lists; null when it holds
// something else.
function bodyParts(text) {
  const out = [];
  let last = 0;
  const found = [
    ...[...text.matchAll(DISPLAY)].map((m) => ({ at: m.index, end: m.index + m[0].length, maths: m[1] ?? m[2] ?? m[5], env: m[3] })),
    ...[...text.matchAll(LIST)].map((m) => ({ at: m.index, end: m.index + m[0].length, list: m[1], items: m[2] })),
  ].sort((a, b) => a.at - b.at);
  for (const f of found) {
    if (f.at < last) return null; // maths inside a list, or the other way round
    out.push({ text: text.slice(last, f.at) });
    out.push(f);
    last = f.end;
  }
  out.push({ text: text.slice(last) });
  return out.filter((p) => p.maths !== undefined || p.list || p.text.trim());
}

export function renderTheorem(text) {
  const env = THEOREM.exec(text);
  if (!env || !THEOREMS[env[1]]) return null;
  const [name, style] = THEOREMS[env[1]];
  let body = env[3];
  let title = null;
  const option = /^\s*\[([^\]]*)\]/.exec(body);
  if (option) {
    title = option[1];
    body = body.slice(option[0].length);
  }
  let labels;
  [labels, body] = takeAll(body, "label");
  const box = element("div", `sc-render-theorem sc-theorem-${style}`);
  const paragraphs = body.trim().split(/\n[ \t]*\n/);
  try {
    paragraphs.forEach((paragraph, n) => {
      const p = element("div", "sc-theorem-paragraph");
      if (n === 0) {
        const head = element(style === "plain" || style === "definition" ? "b" : "i", "sc-theorem-head");
        head.append(style === "proof" && title !== null ? title : name);
        if (title && style !== "proof") head.append(" (", ...inlineNodes(title), ")");
        head.append(". ");
        p.append(head);
        if (labels.length) box.append(element("span", "sc-render-label sc-theorem-label", labels.join(", ")));
      }
      const parts = bodyParts(paragraph);
      if (!parts) throw new Error("maths and lists nested");
      for (const part of parts) {
        if (part.maths !== undefined) {
          p.append(displayMaths(part.maths, part.env));
          continue;
        }
        if (part.list) {
          const items = element(part.list === "enumerate" ? "ol" : "ul", "sc-theorem-list");
          for (const item of part.items.split(/\\item\b/).slice(1)) {
            const li = element("li");
            li.append(...inlineNodes(item.trim()));
            items.append(li);
          }
          p.append(items);
          continue;
        }
        if (/\\begin\{/.test(part.text)) throw new Error("an environment the Word view can't show");
        const span = element("span", "sc-theorem-text");
        span.append(...inlineNodes(part.text.trim()));
        p.append(span);
      }
      box.append(p);
    });
  } catch {
    return null; // maths KaTeX can't read, or an environment it doesn't know
  }
  if (style === "proof") box.lastChild.append(element("span", "sc-qed", "∎"));
  return { node: box, what: style === "proof" ? "Proof" : name };
}
