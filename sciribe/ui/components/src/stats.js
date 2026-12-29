// Word and character counts for the status bar.
//
// Counts follow Word: a word is a run of characters between spaces that holds
// at least one letter or digit, so "AI-based" is one word. Japanese and Chinese
// have no spaces, so runs in those scripts are split with Intl.Segmenter.
// Text pending deletion is not counted, and text pending insertion is, so the
// numbers describe the document as it reads with the changes accepted.

import { changeCount } from "./tracked_changes.js";
import { commentCount } from "./comments.js";

const CJK = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/u;
const HAS_WORD = /[\p{L}\p{N}]/u;
const segmenter = typeof Intl !== "undefined" && Intl.Segmenter ? new Intl.Segmenter(undefined, { granularity: "word" }) : null;

function countWords(text) {
  let words = 0;
  for (const token of text.split(/\s+/)) {
    if (!HAS_WORD.test(token)) continue;
    if (segmenter && CJK.test(token)) {
      for (const part of segmenter.segment(token)) if (part.isWordLike) words++;
    } else {
      words++;
    }
  }
  return words;
}

export function countText(text) {
  const flat = text.replace(/\n/g, "");
  return {
    words: countWords(text),
    chars: [...flat].length,
    charsNoSpaces: [...flat.replace(/\s/g, "")].length,
  };
}

// Visible text between two positions; paragraphs are joined with newlines.
// LaTeX blocks are source code, not prose, so they are not counted.
function visibleText(doc, from, to) {
  const parts = [];
  doc.nodesBetween(from, to, (node, pos) => {
    if (node.type.name === "latexBlock") return false;
    if (node.type.name === "footnote") {
      // Its text counts, apart from the word it follows (step 7a-2); not one pending deletion.
      if (node.marks.some((m) => m.type.name === "deletion")) return false;
      parts[parts.length - 1] += " ";
      return true;
    }
    if (node.isTextblock) {
      parts.push("");
      return true;
    }
    if (node.isText) {
      if (!node.marks.some((m) => m.type.name === "deletion")) {
        const start = Math.max(from, pos) - pos;
        const end = Math.min(to, pos + node.text.length) - pos;
        parts[parts.length - 1] += node.text.slice(start, end);
      }
      return false;
    }
    return true;
  });
  return parts.join("\n");
}

export function documentStats(state) {
  const { doc, selection } = state;
  return {
    ...countText(visibleText(doc, 0, doc.content.size)),
    selection: selection.empty ? null : countText(visibleText(doc, selection.from, selection.to)),
    changes: changeCount(doc),
    comments: commentCount(doc),
    block: currentBlock(selection),
    align: currentAlign(selection),
    marks: currentMarks(state),
  };
}

// The formatting at the cursor (or the start of the selection), for the toolbar.
const SHOWN_MARKS = ["bold", "italic", "underline", "strike", "subscript", "superscript"];
function currentMarks(state) {
  const marks = state.storedMarks || state.selection.$from.marks();
  return marks.map((m) => m.type.name).filter((name) => SHOWN_MARKS.includes(name));
}

// The manual alignment of the block at the cursor: null follows the template,
// "heading" means it can't be aligned by hand.
function currentAlign(selection) {
  const node = selection.$from.depth >= 1 ? selection.$from.node(1) : null;
  if (!node) return null;
  // Headings, quotations and LaTeX blocks follow the template's alignment.
  if (["heading", "latexBlock", "blockquote", "title", "abstract", "keywords"].includes(node.type.name)) return "heading";
  return node.attrs.align ?? null;
}

// The style of the paragraph at the cursor, for the toolbar's Style picker.
function currentBlock(selection) {
  const node = selection.$from.depth >= 1 ? selection.$from.node(1) : null;
  if (!node) return "p";
  // Inside a list: the innermost list's kind.
  for (let d = selection.$from.depth; d >= 1; d--) {
    const name = selection.$from.node(d).type.name;
    if (name === "bulletList") return "ul";
    if (name === "orderedList") return "ol";
  }
  if (node.type.name === "heading") return `h${node.attrs.level}`;
  if (node.type.name === "blockquote") return "quote";
  if (node.type.name === "latexBlock") return "latex";
  if (["title", "abstract", "keywords"].includes(node.type.name)) return node.type.name;
  return "p";
}
