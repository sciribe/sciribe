// An AI answer in the side panel (PLAN.md §2.4): Markdown (paragraphs, lists, bold,
// code) with maths typeset by KaTeX (§7). The text arrives in pieces while the model
// writes; each piece redraws the answer. HTML in the answer is shown as text, never
// run: the model's output is not trusted.

import MarkdownIt from "markdown-it";
import katex from "katex";

const md = new MarkdownIt({ html: false, linkify: false, breaks: false });

// Links open nothing inside Sciribe's window.
md.renderer.rules.link_open = () => "<span class=\"sc-answer-link\">";
md.renderer.rules.link_close = () => "</span>";

let katexStyled = false;
export function styleKatex() {
  if (katexStyled) return;
  katexStyled = true;
  const link = document.createElement("link");
  link.rel = "stylesheet";
  link.href = new URL("./katex/katex.min.css", import.meta.url).href;
  document.head.appendChild(link);
}

// Maths written as $$…$$, \[…\] (display) or $…$, \(…\) (inline). A $ is maths only
// when no space follows the opening $ and none comes before the closing one, and no
// digit follows it, so "costs $5 and $10" stays text.
const MATH = /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)|\$(?!\s)((?:\\\$|[^$\n])+?)(?<!\s)\$(?!\d)/g;

function typeset(tex, display) {
  try {
    return katex.renderToString(tex.trim(), { displayMode: display, throwOnError: false, output: "html" });
  } catch {
    return `<code>${tex.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c])}</code>`;
  }
}

// Maths is set aside before Markdown reads the text (Markdown would take its _ and *
// as emphasis), then put back typeset.
export function renderAnswer(text) {
  const maths = [];
  // An unfinished formula at the end (still arriving) is left as it is.
  const source = (text || "").replace(MATH, (whole, a, b, c, d) => {
    const display = a !== undefined || b !== undefined;
    maths.push(typeset(a ?? b ?? c ?? d, display));
    return display ? `\n\nSCMATH${maths.length - 1}X\n\n` : `SCMATH${maths.length - 1}X`;
  });
  let html = md.render(source);
  html = html.replace(/<p>SCMATH(\d+)X<\/p>|SCMATH(\d+)X/g, (_, block, inline) => {
    const i = Number(block ?? inline);
    return block !== undefined ? `<div class="sc-answer-math">${maths[i]}</div>` : maths[i];
  });
  return html;
}

export function createAnswerView(element) {
  styleKatex();
  element.classList.add("sc-answer-text");
  let pending = null;
  return {
    // The whole answer so far; drawn at most once a frame.
    setText(text) {
      pending = text;
      requestAnimationFrame(() => {
        if (pending === null) return;
        element.innerHTML = renderAnswer(pending);
        pending = null;
      });
    },
    text: () => element.innerText,
  };
}
