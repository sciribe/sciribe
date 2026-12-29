// LaTeX blocks the Word view can show as they look in the paper (PLAN.md step 10b-2):
// display equations typeset by KaTeX, and code listings in monospace with colours.
// The source stays the block's content; this only draws it. A block that isn't one of
// these, or that KaTeX can't read, is shown as source, as before.

import katex from "katex";
import hljs from "highlight.js/lib/core";
import bash from "highlight.js/lib/languages/bash";
import c from "highlight.js/lib/languages/c";
import cpp from "highlight.js/lib/languages/cpp";
import fortran from "highlight.js/lib/languages/fortran";
import go from "highlight.js/lib/languages/go";
import haskell from "highlight.js/lib/languages/haskell";
import java from "highlight.js/lib/languages/java";
import javascript from "highlight.js/lib/languages/javascript";
import json from "highlight.js/lib/languages/json";
import julia from "highlight.js/lib/languages/julia";
import kotlin from "highlight.js/lib/languages/kotlin";
import latex from "highlight.js/lib/languages/latex";
import matlab from "highlight.js/lib/languages/matlab";
import python from "highlight.js/lib/languages/python";
import r from "highlight.js/lib/languages/r";
import rust from "highlight.js/lib/languages/rust";
import scala from "highlight.js/lib/languages/scala";
import sql from "highlight.js/lib/languages/sql";
import typescript from "highlight.js/lib/languages/typescript";
import xml from "highlight.js/lib/languages/xml";
import yaml from "highlight.js/lib/languages/yaml";
import { styleKatex } from "./ai_answer.js";
import { inlineMaths } from "./latex_pieces.js";
import { renderAlgorithm, renderTheorem } from "./latex_structures.js";

const LANGUAGES = {
  bash, c, cpp, fortran, go, haskell, java, javascript, json, julia, kotlin, latex, matlab,
  python, r, rust, scala, sql, typescript, xml, yaml,
};
for (const [name, language] of Object.entries(LANGUAGES)) hljs.registerLanguage(name, language);

// Names as listings and minted write them.
const ALIASES = {
  "c++": "cpp", "[sharp]c": "c", "[ansi]c": "c", sh: "bash", shell: "bash", python3: "python",
  py: "python", js: "javascript", ts: "typescript", html: "xml", tex: "latex", octave: "matlab",
};
const languageOf = (name) => {
  const key = (name || "").trim().toLowerCase();
  const found = ALIASES[key] || key;
  return LANGUAGES[found] ? found : null;
};

// Without the comments and blank lines around it.
const trimmed = (source) => source.replace(/(^|\n)\s*%[^\n]*/g, "$1").trim();

// Display maths: the environment's body, in a form KaTeX reads. Numbers are left out
// (they come with numbering in Phase 5); the label is shown beside the equation.
const MATH_ENVS = {
  equation: (body) => body,
  displaymath: (body) => body,
  align: (body) => `\\begin{align*}${body}\\end{align*}`,
  flalign: (body) => `\\begin{align*}${body}\\end{align*}`,
  gather: (body) => `\\begin{gather*}${body}\\end{gather*}`,
  multline: (body) => `\\begin{gather*}${body}\\end{gather*}`,
  alignat: (body) => `\\begin{alignat*}${body}\\end{alignat*}`,
  eqnarray: (body) => `\\begin{array}{rcl}${body}\\end{array}`,
};

// The numbers (step 4a-1): a placeholder tag on each numbered line, which the drawing
// turns into a counter (`.sc-eqno`), so equations number themselves in page order as
// the PDF does. equation: one number; align, gather, flalign, alignat: one per line but
// those with \nonumber or \notag; multline: one, on its last line; starred forms,
// \[ \] and $$ none. A line with its own \tag keeps it.
const NUMBER_TAG = "\\tag{\\text{SCEQNO}}";
// A line left without a number (\nonumber) in a numbered align: a place to click to
// number it again (step 4a-5), drawn only while the equation is pointed at.
const OFF_TAG = "\\tag{\\text{SCEQOFF}}";
const OFF = /\\(nonumber|notag)\b/g;
const PER_LINE = ["align", "gather", "flalign", "alignat"];

// The lines of an environment's body: split at \\ outside braces and inner environments.
export function mathLines(body) {
  const lines = [];
  let depth = 0;
  let last = 0;
  for (let i = 0; i < body.length; i++) {
    const ch = body[i];
    if (ch === "\\") {
      if (body.startsWith("\\begin{", i)) depth++;
      else if (body.startsWith("\\end{", i)) depth--;
      else if (body[i + 1] === "\\" && depth === 0) {
        lines.push(body.slice(last, i));
        last = i + 2;
      }
      i++;
    } else if (ch === "{") depth++;
    else if (ch === "}") depth--;
  }
  lines.push(body.slice(last));
  return lines;
}

// The numbered lines of an equation's source (step 4a-2), by the same rule as the
// drawing: each with its text, its \label (or ""), and where a \label goes (the end of
// the line's text, as an offset in the source). [] when it isn't an equation or has
// no number.
export function numberedLines(source) {
  const lead = source.length - source.trimStart().length;
  const text = source.trim();
  const env = /^\\begin\{([a-z]+)(\*?)\}(\{[^}]*\})?/.exec(text);
  if (!env || env[2] || !MATH_ENVS[env[1]] || env[1] === "displaymath" || env[1] === "eqnarray") return [];
  const close = new RegExp(`\\\\end\\{${env[1]}\\*?\\}$`).exec(text);
  if (!close) return [];
  const start = lead + env[0].length;
  const body = source.slice(start, lead + close.index);
  const label = (line) => /\\label\{([^}]*)\}/.exec(line)?.[1]?.trim() || "";
  const free = (line) => !/\\(nonumber|notag|tag)\b/.test(line);
  const plainText = (line) =>
    line
      .replace(/\\label\{[^}]*\}/g, "")
      .replace(/\\(begin|end)\{aligned\}/g, "")
      .replace(/(?<!\\)&/g, "")
      .replace(/\\(nonumber|notag)\b/g, "")
      .replace(/\s+/g, " ")
      .trim();
  const endOf = (from, line) => from + line.replace(/\s+$/, "").length;
  if (env[1] === "equation") {
    return free(body) ? [{ text: plainText(body), label: label(body), labelAt: endOf(start, body) }] : [];
  }
  const lines = mathLines(body);
  const out = [];
  let at = start;
  lines.forEach((line, i) => {
    const real = i < lines.length - 1 || line.trim() !== "";
    const numberedHere = env[1] === "multline" ? i === lines.length - 1 - (lines.at(-1).trim() ? 0 : 1) && free(body) : PER_LINE.includes(env[1]) && real && free(line);
    if (numberedHere) out.push({ text: plainText(line), label: label(line), labelAt: endOf(at, line) });
    at += line.length + 2;
  });
  return out;
}

function numbered(env, star, body) {
  if (star || !env) return body;
  const free = (line) => !/\\(nonumber|notag|tag)\b/.test(line);
  if (env === "equation") return free(body) ? `${body} ${NUMBER_TAG}` : body;
  const lines = mathLines(body);
  // A \\ at the very end adds no numbered line.
  const real = lines.map((l, i) => i < lines.length - 1 || l.trim() !== "");
  if (env === "multline") {
    const last = real.lastIndexOf(true);
    return lines.map((l, i) => (i === last && free(body) ? `${l} ${NUMBER_TAG}` : l)).join("\\\\");
  }
  if (!PER_LINE.includes(env)) return body;
  return lines
    .map((l, i) => {
      if (!real[i] || /\\tag\b/.test(l)) return l;
      return free(l) ? `${l} ${NUMBER_TAG}` : `${l.replace(OFF, "")} ${OFF_TAG}`;
    })
    .join("\\\\");
}

function mathOf(text, numbers = false) {
  let body = null;
  let tex = null;
  let name = null;
  let star = false;
  const env = /^\\begin\{([a-z]+)(\*?)\}([\s\S]*)\\end\{\1\*?\}$/.exec(text);
  if (env && MATH_ENVS[env[1]]) {
    [, name, star, body] = env;
    star = !!star;
    tex = MATH_ENVS[name];
  } else {
    const bare = /^\\\[([\s\S]*)\\\]$/.exec(text) || /^\$\$([\s\S]*)\$\$$/.exec(text);
    if (!bare) return null;
    body = bare[1];
    tex = (b) => b;
  }
  const labels = [...body.matchAll(/\\label\{([^}]*)\}/g)].map((m) => m[1]);
  const marked = numbers ? numbered(name, star, body) : body;
  const clean = marked.replace(/\\label\{[^}]*\}|\\nonumber\b|\\notag\b/g, "");
  return { tex: tex(clean), labels };
}

// Code: lstlisting [options], minted [options]{language}, verbatim.
function codeOf(text) {
  let m = /^\\begin\{lstlisting\}(?:\[([^\]]*)\])?\n?([\s\S]*?)\n?\\end\{lstlisting\}$/.exec(text);
  if (m) {
    const options = Object.fromEntries(
      (m[1] || "").split(",").map((o) => o.split("=").map((s) => s.trim().replace(/^\{|\}$/g, ""))).filter((o) => o[0]),
    );
    return { code: m[2], language: languageOf(options.language), caption: options.caption || "", numbers: !!options.numbers && options.numbers !== "none" };
  }
  m = /^\\begin\{minted\}(?:\[([^\]]*)\])?\{([^}]*)\}\n?([\s\S]*?)\n?\\end\{minted\}$/.exec(text);
  if (m) return { code: m[3], language: languageOf(m[2]), caption: "", numbers: /linenos/.test(m[1] || "") };
  m = /^\\begin\{(verbatim|Verbatim)\}(?:\[[^\]]*\])?\n?([\s\S]*?)\n?\\end\{\1\}$/.exec(text);
  if (m) return { code: m[2], language: null, caption: "", numbers: false };
  return null;
}

const element = (tag, className, text) => {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text) el.textContent = text;
  return el;
};

// The block drawn as in the paper, with what it is (for its tooltip), or null when it
// is shown as source.
export function renderLatex(source, { numbers = false } = {}) {
  const text = trimmed(source);
  const math = mathOf(text, numbers);
  if (math) {
    let html;
    try {
      html = katex.renderToString(math.tex.trim(), { displayMode: true, throwOnError: true, output: "html" });
    } catch {
      return null; // a command KaTeX doesn't know (a macro from the preamble, say)
    }
    styleKatex();
    const box = element("div", "sc-render-math");
    const maths = element("div", "sc-render-math-body");
    maths.innerHTML = html;
    // The placeholder tags become numbers counted in page order (CSS counter sc-eq).
    for (const tag of maths.querySelectorAll(".katex-tag .mord.text")) {
      if (tag.textContent.includes("SCEQNO")) tag.replaceChildren(element("span", "sc-eqno"));
      else if (tag.textContent.includes("SCEQOFF")) tag.replaceChildren(element("span", "sc-eqno-off"));
    }
    box.append(maths);
    if (math.labels.length) box.append(element("span", "sc-render-label", math.labels.join(", ")));
    return { node: box, what: "Equation" };
  }
  const code = codeOf(text);
  if (code) {
    const box = element("div", "sc-render-code");
    if (code.caption) box.append(element("div", "sc-render-caption", code.caption));
    const pre = element("pre", code.numbers ? "sc-numbered" : "");
    const lines = (code.language ? hljs.highlight(code.code, { language: code.language }).value : escape(code.code)).split("\n");
    for (const line of lines) {
      const row = element("code");
      row.innerHTML = line || " ";
      pre.append(row);
    }
    box.append(pre);
    return { node: box, what: "Code" };
  }
  return renderAlgorithm(text) || renderTheorem(text);
}

// Why KaTeX can't typeset an equation's source (its box shows it), or "" when it can.
export function mathError(source) {
  const math = mathOf(trimmed(source));
  if (!math) return "";
  try {
    katex.renderToString(math.tex.trim(), { displayMode: true, throwOnError: true, output: "html" });
    return "";
  } catch (error) {
    return String(error.message || error).replace(/^KaTeX parse error: /, "");
  }
}

// An inline LaTeX piece (step 10b-3): inline maths typeset, a command as its source in
// a small monospace chip; maths KaTeX can't read is shown as a chip too.
export function renderInlineLatex(source) {
  const tex = inlineMaths(source);
  if (tex !== null) {
    try {
      const html = katex.renderToString(tex, { displayMode: false, throwOnError: true, output: "html" });
      styleKatex();
      const span = element("span", "sc-piece-math");
      span.innerHTML = html;
      return span;
    } catch {
      // shown as source below
    }
  }
  return element("span", "sc-piece", source);
}

const escape = (s) => s.replace(/[&<>]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[ch]);
