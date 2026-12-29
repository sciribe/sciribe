// Styles for the Word view, the AI toolbar, tracked changes and the PDF panel,
// following mockup/Main.dc.html. Injected once.

import { tx } from "./text.js";

const CSS = `
/* Word view: the text sits on white page cards (mockup), in the template's
   font (--sc-word-font) at a reading size, not the template's point size. */
.sc-word-page {
  max-width: 720px;
  box-sizing: border-box;
  margin: 28px auto 60px;
  padding: 56px 64px 80px;
  min-height: calc(100% - 88px);
  background: #fff;
  border-radius: 4px;
  box-shadow: 0 1px 3px rgba(20, 30, 60, 0.12);
  outline: none;
  font-family: var(--sc-word-font, "Source Serif 4", Georgia, serif);
  font-size: 18px;
  line-height: calc(1.6 * var(--sc-align-line, 1)); /* the template's line spacing (7a-2c) */
  color: #1d2433;
  position: relative;
}
/* TipTap's "break-spaces" can wrap a space to the start of a line, which shows
   in justified text; ProseMirror's own pre-wrap keeps it at the line end. */
.sc-word-page.ProseMirror { white-space: pre-wrap; }
.sc-word-page p { margin: 0 0 14px; }
/* Alignment: the template's (CSS variables) unless the block has its own. */
.sc-word-page > p, .sc-word-page > ul, .sc-word-page > ol { text-align: var(--sc-align-body, left); hyphens: auto; }
.sc-word-page > h1 { text-align: var(--sc-align-h1, left); }
.sc-word-page > h2 { text-align: var(--sc-align-h2, left); }
.sc-word-page > h3 { text-align: var(--sc-align-h3, left); }
.sc-word-page > [data-align="left"] { text-align: left; }
.sc-word-page > [data-align="center"] { text-align: center; }
.sc-word-page > [data-align="right"] { text-align: right; }
.sc-word-page > [data-align="justify"] { text-align: justify; }
/* Centred and right-aligned lists keep the bullet next to the text, as in the PDF. */
.sc-word-page [data-align="center"] li, .sc-word-page [data-align="right"] li { list-style-position: inside; }
.sc-word-page [data-align="center"] li > p, .sc-word-page [data-align="right"] li > p { display: inline; }
.sc-word-page h1, .sc-word-page h2, .sc-word-page h3 { line-height: 1.3; letter-spacing: normal; color: #1d2433; }
.sc-word-page h1 { font-size: 20px; font-weight: 700; margin: 26px 0 8px; }
.sc-word-page h2 { font-size: 18px; font-weight: 700; margin: 22px 0 6px; }
.sc-word-page h3 { font-size: 17px; font-weight: 700; font-style: italic; margin: 18px 0 4px; }
.sc-word-page > :first-child { margin-top: 0; }
/* The opening fields (PLAN.md §2.2.2, mockup/OpeningFields.html). On hover a small
   tag above the field gives its name and ✕. The side padding lets the outline sit
   outside the text, which lines up with the body. */
.sc-field { position: relative; margin: 0 -8px 18px; padding: 4px 8px; border-radius: 4px; }
.sc-field:hover { box-shadow: 0 0 0 1px #dde2ea; }
.sc-field-tag {
  position: absolute; top: -11px; left: 6px; z-index: 1; display: none; align-items: center; gap: 2px;
  font: 11px/18px Inter, system-ui, sans-serif; color: #5b6475; background: #fff;
  border: 1px solid #dde2ea; border-radius: 4px; padding: 0 2px 0 6px; user-select: none;
}
.sc-field:hover > .sc-field-tag { display: inline-flex; }
.sc-field-tag button {
  border: 0; background: none; cursor: pointer; color: #5b6475; font: inherit;
  padding: 0 4px; border-radius: 3px; line-height: 16px;
}
.sc-field-tag button:hover { background: #ebebeb; color: #c50f1f; }
.sc-field-tag .sc-field-ai { color: #2453c4; font-weight: 600; }
.sc-field-tag .sc-field-ai:hover { background: #eef2fb; color: #2453c4; }
.sc-field-tag .sc-field-ai[aria-disabled="true"] { color: #a3aab8; font-weight: 400; cursor: default; }
.sc-field-tag .sc-field-ai[aria-disabled="true"]:hover { background: none; }
.sc-field-tag .sc-field-ai-again { font-size: 13px; }
/* Literature review's button beside a Related work heading (step 9a-1), while the
   cursor is in that section: the opening fields' ✦ buttons' look. */
.sc-review-entry { position: absolute; margin-left: 10px; margin-top: 3px; user-select: none; white-space: nowrap; }
.sc-review-entry button {
  font: 600 11px/18px Inter, system-ui, sans-serif; color: #2453c4; background: #fff;
  border: 1px solid #dde2ea; border-radius: 4px; padding: 0 6px; cursor: pointer;
}
.sc-review-entry button:hover { background: #eef2fb; }
.sc-review-entry button + button { margin-left: 6px; }
.sc-review-entry .sc-review-reset { color: #5b6475; font-weight: 500; }
.sc-ins .sc-chip { border-style: dashed; border-color: #2e7d4f; background: #dff1e5; }
.sc-field-count { padding: 0 4px 0 2px; color: #5b6475; }
.sc-field-count-off { color: #c50f1f; font-weight: 600; }
.sc-field-title .sc-field-content { font-size: 28px; line-height: 1.25; text-align: center; }
.sc-field-abstract .sc-field-content { font-size: 15px; line-height: 1.55; text-align: justify; hyphens: auto; }
.sc-field-abstract .sc-field-content p { margin: 0 0 8px; }
.sc-field-abstract .sc-field-content p:last-child { margin-bottom: 0; }
.sc-field-keywords .sc-field-content { font-size: 15px; line-height: 1.9; }
.sc-field-label { font-weight: 700; font-style: italic; }
.sc-label-font-bold .sc-field-label { font-style: normal; }
.sc-label-font-italic .sc-field-label { font-weight: 400; }
.sc-label-font-plain .sc-field-label { font-weight: 400; font-style: normal; }
/* A label on its own line (the template's Heading style, step 7a-2d). */
.sc-label-heading-abstract .sc-field-abstract .sc-field-label,
.sc-label-heading-keywords .sc-field-keywords .sc-field-label { display: block; font-style: normal; font-weight: 700; }
.sc-label-heading-center.sc-label-heading-abstract .sc-field-abstract .sc-field-label,
.sc-label-heading-center.sc-label-heading-keywords .sc-field-keywords .sc-field-label { text-align: center; }
.sc-title-left .sc-field-title .sc-field-content { text-align: left; }
.sc-title-left .sc-authors { justify-content: flex-start; text-align: left; }
/* The authors: a card per author, as IEEE lays them out (mockup/OpeningFields.html).
   Click a card to edit it; drag it to reorder. */
.sc-authors { display: flex; flex-wrap: wrap; justify-content: center; gap: 10px 26px; text-align: center; font-size: 13px; line-height: 1.45; }
.sc-author { cursor: pointer; border-radius: 4px; padding: 4px 8px; min-width: 150px; user-select: none; }
.sc-author:hover { background: #f2f5fb; }
.sc-author.sc-drop { box-shadow: inset 3px 0 0 #2453c4; }
.sc-author-name { font-size: 14px; }
.sc-author-place { font-style: italic; }
.sc-author-email { font-family: "JetBrains Mono", monospace; font-size: 11px; }
.sc-author-membership { font-style: italic; font-weight: normal; }
.sc-orcid {
  display: inline-block; margin-left: 4px; width: 14px; height: 14px; border-radius: 50%; background: #a6ce39;
  color: #fff; font: 700 8px/14px Inter, system-ui, sans-serif; text-align: center; vertical-align: 2px;
}
.sc-authors-button {
  border: 1px dashed #c9d1de; background: #fff; border-radius: 4px; padding: 0 10px; cursor: pointer;
  font: 12px/24px Inter, system-ui, sans-serif; color: #5b6475;
}
.sc-authors-button:hover { border-color: #2453c4; color: #2453c4; background: #f2f5fb; }
.sc-add-author { display: block; margin: 8px auto 0; }
.sc-authors-hand {
  display: flex; align-items: center; justify-content: center; gap: 8px; padding: 6px;
  font: 13px Inter, system-ui, sans-serif; color: #5b6475;
}
.sc-authors-note { text-align: center; font: 12px Inter, system-ui, sans-serif; color: #8a93a3; margin-top: 6px; }
/* A keyword chip: dragged to reorder, ✕ to remove. */
.sc-chip {
  display: inline-flex; align-items: center; gap: 2px; margin: 0 4px 0 0; padding: 0 2px 0 8px;
  border-radius: 10px; background: #ebebeb; font: 13px/22px Inter, system-ui, sans-serif; color: #1d2433;
  cursor: grab; user-select: none; vertical-align: 1px;
}
.sc-chip.ProseMirror-selectednode { outline: 2px solid #2453c4; }
.sc-chip button {
  border: 0; background: none; cursor: pointer; color: #5b6475; font: inherit; line-height: 16px;
  padding: 0 4px; border-radius: 8px;
}
.sc-chip button:hover { background: #d6d6d6; color: #c50f1f; }
/* "+ Abstract": puts a removed field back, at the right edge where it goes. Faint
   until hovered, so it is there to find without drawing the eye. */
.sc-field-add { display: flex; justify-content: flex-end; gap: 6px; margin: -6px 0 6px; user-select: none; }
.sc-field-add button {
  border: 1px dashed #c9d1de; background: #fff; border-radius: 4px; padding: 0 8px; cursor: pointer;
  font: 11px/20px Inter, system-ui, sans-serif; color: #6b7280;
}
.sc-field-add button:hover { border-style: solid; border-color: #2453c4; color: #2453c4; background: #f2f5fb; }
/* A missing field the venue requires (step 7a-2d), in both views. */
.sc-field-add button.sc-required, .sc-cm-field-add button.sc-required { border-color: #d9a23a; color: #8a5a00; background: #fff6e0; }
/* Grey placeholder text in an empty field, and the start-up hint in an empty body. */
.sc-ph { color: #8a93a3; pointer-events: none; user-select: none; }
.sc-ph-body { font: 15px Inter, system-ui, sans-serif; color: #6b7280; }

/* The opening fields in the LaTeX view: "+ Abstract" where a missing field goes, and
   "Edit authors" beside \\author, with its menu. */
.sc-cm-field-add { display: flex; justify-content: flex-end; gap: 6px; padding: 2px 8px 2px 0; user-select: none; }
.sc-cm-field-add button, .sc-cm-authors button {
  border: 1px dashed #c9d1de; background: #fff; border-radius: 4px; padding: 0 8px; cursor: pointer;
  font: 11px/20px Inter, system-ui, sans-serif; color: #8a93a3;
}
.sc-cm-field-add button:hover, .sc-cm-authors button:hover { border-style: solid; border-color: #2453c4; color: #2453c4; background: #f2f5fb; }
.sc-cm-authors { margin-left: 12px; user-select: none; }
.sc-cm-menu {
  position: fixed; z-index: 7000; min-width: 200px; padding: 4px; background: #fff; border-radius: 8px;
  border: 1px solid #e0e0e0; box-shadow: 0 8px 16px rgba(0, 0, 0, 0.14); display: flex; flex-direction: column;
}
.sc-cm-menu button {
  border: 0; background: none; text-align: left; padding: 6px 10px; border-radius: 4px; cursor: pointer;
  font: 13px Inter, system-ui, sans-serif; color: #1d2433;
}
.sc-cm-menu button:hover { background: #f0f0f0; }

/* \cite{…} key completion in the LaTeX view (latex_cite.js) */
.sc-cite-menu {
  position: fixed; z-index: 7000; width: 430px; max-height: 280px; overflow-y: auto; padding: 4px; background: #fff;
  border: 1px solid #d3d9e4; border-radius: 8px; box-shadow: 0 10px 28px rgba(20, 30, 60, 0.18);
  font: 13px Inter, system-ui, sans-serif; color: #1d2433;
}
.sc-cite-item { display: flex; gap: 10px; align-items: baseline; padding: 5px 8px; border-radius: 5px; cursor: pointer; min-width: 0; }
.sc-cite-item.active { background: #e6eaf2; }
.sc-cite-key { flex: none; font: 12px "JetBrains Mono", ui-monospace, monospace; font-weight: 600; }
.sc-cite-about { color: #5b6475; font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.sc-cite-tip { white-space: pre-line; max-width: 440px; padding: 6px 9px; font: 12px/1.45 system-ui, -apple-system, sans-serif; color: #1f2430; }
/* Insert citation's search box (cite_picker.js) */
.sc-pick { width: 460px; max-height: none; overflow: visible; display: flex; flex-direction: column; gap: 4px; }
.sc-pick-input {
  border: 1px solid #d3d9e4; border-radius: 6px; padding: 6px 9px; font: inherit; outline: none; margin: 4px;
}
.sc-pick-input:focus { border-color: #2453c4; box-shadow: 0 0 0 2px rgba(36, 83, 196, 0.15); }
.sc-pick-list { max-height: 280px; overflow-y: auto; }
.sc-pick-item { padding: 6px 9px; border-radius: 5px; cursor: pointer; }
.sc-pick-item.active { background: #e6eaf2; }
.sc-pick-who { display: flex; gap: 8px; align-items: baseline; font-weight: 600; font-size: 12.5px; }
.sc-pick-who .sc-cite-key { margin-left: auto; font-weight: 400; color: #5b6475; }
.sc-pick-title { color: #3d4658; font-size: 12.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sc-pick-empty { padding: 10px 9px; color: #5b6475; }
.sc-pick-add {
  align-self: flex-start; margin: 2px 4px 4px; padding: 4px 6px; border: none; background: none; color: #2453c4;
  font: inherit; font-size: 12.5px; cursor: pointer; border-radius: 4px;
}
.sc-pick-add:hover { background: #eef2fb; }

/* The folded preamble in the LaTeX view: one line that shows it when clicked. */
.sc-cm-preamble {
  display: inline-block; padding: 0 8px; border-radius: 4px; cursor: pointer; user-select: none;
  background: #f0f2f6; border: 1px solid #dde2ea; color: #5b6475; font: 12px/20px Inter, system-ui, sans-serif;
}
.sc-cm-preamble:hover { background: #e6eaf2; color: #2453c4; border-color: #c9d1de; }

/* A notice with one action ("Abstract removed. Undo"), like the app's toasts. */
.sc-toast {
  position: fixed; left: 50%; bottom: 24px; transform: translateX(-50%); z-index: 7000;
  display: flex; align-items: center; gap: 16px; padding: 8px 10px 8px 14px; border-radius: 8px;
  background: #242424; color: #fff; font: 13px Inter, system-ui, sans-serif;
  box-shadow: 0 8px 16px rgba(0, 0, 0, 0.14);
}
.sc-toast[hidden] { display: none; }
.sc-toast button {
  border: 0; background: none; color: #8fb0ff; font: 600 13px Inter, system-ui, sans-serif;
  cursor: pointer; padding: 2px 6px; border-radius: 4px;
}
.sc-toast button:hover { background: rgba(255, 255, 255, 0.1); }

/* Manual page break: a dashed line with a label; the page gap from the PDF follows it. */
.sc-page-break {
  margin: 10px 0 14px; border-top: 1px dashed #b7c0cf; height: 0; text-align: center; user-select: none;
}
.sc-page-break span {
  position: relative; top: -9px; padding: 0 8px; background: #fff;
  font: 11px Inter, system-ui, sans-serif; color: #5b6475;
}
.sc-page-break.ProseMirror-selectednode { border-top-color: #2453c4; }
.sc-column-break { border-top-style: dotted; } /* step 7c */

/* Lists */
.sc-word-page ul, .sc-word-page ol { margin: 0 0 14px; padding-left: 1.6em; }
/* The page's base styles take list markers away; a list shows its bullets and numbers. */
.sc-word-page ul { list-style-type: disc; }
.sc-word-page ol { list-style-type: decimal; }
.sc-word-page li { display: list-item; }
.sc-word-page li > p { margin: 0 0 4px; }
/* A block quotation, indented on both sides as LaTeX's quote environment sets it */
.sc-word-page > blockquote { margin: 0 0 14px; padding: 0 2.5em; text-align: var(--sc-align-body, left); }
.sc-word-page > blockquote > p { margin: 0 0 8px; }
.sc-word-page > blockquote > p:last-child { margin-bottom: 0; }
.sc-word-page li > ul, .sc-word-page li > ol { margin: 0; }
.sc-word-page ul ul { list-style-type: circle; }
.sc-word-page ul ul ul { list-style-type: square; }
.sc-word-page ol ol { list-style-type: lower-alpha; }
.sc-word-page ol ol ol { list-style-type: lower-roman; }

/* Right-click menu (PLAN.md §2.4) */
.sc-context-menu {
  position: fixed; z-index: 3100; display: none; min-width: 230px; padding: 4px;
  background: #fff; border: 1px solid #d3d9e4; border-radius: 8px;
  box-shadow: 0 10px 28px rgba(20, 30, 60, 0.18); font: 13px Inter, system-ui, sans-serif; color: #1d2433;
}
.sc-cm-item {
  display: flex; width: 100%; justify-content: flex-start; gap: 24px; align-items: center;
  background: transparent; border: 0; border-radius: 5px; padding: 5px 10px; font: inherit; color: inherit;
  cursor: pointer; text-align: left;
}
.sc-cm-item.sc-cm-active { background: #e6eaf2; outline: none; }
.sc-cm-item.sc-cm-disabled { color: #a7aebb; cursor: default; }
.sc-cm-key { color: #8a93a3; font-size: 12px; margin-left: auto; }
.sc-cm-icon { display: flex; flex: none; margin-right: -14px; color: #4a5263; }
.sc-cm-item.sc-cm-disabled .sc-cm-icon { color: inherit; }
.sc-icon { display: inline-flex; align-items: center; justify-content: center; }

/* Page breaks from the PDF: a gap between page cards, full card width. */
.sc-page-gap {
  display: block; position: relative; height: 34px; margin: 16px -64px 18px;
  background: #e9ecf1; user-select: none; cursor: default; text-indent: 0;
  box-shadow: inset 0 5px 5px -5px rgba(20, 30, 60, 0.18), inset 0 -5px 5px -5px rgba(20, 30, 60, 0.18);
}
p .sc-page-gap { margin: 8px -64px 10px; }
.sc-page-label {
  position: absolute; right: 12px; top: 50%; transform: translateY(-50%);
  font: 11px Inter, system-ui, sans-serif; color: #5b6475; font-style: normal; font-weight: 400;
}

/* Text colour and highlight from the palette (PLAN.md §2.2.1). */
.sc-highlight { color: inherit; padding: 0; border-radius: 2px; }

/* Tracked changes (mockup colours). */
.sc-ins { background: #dff1e5; text-decoration: underline; text-decoration-color: #2e7d4f; color: inherit; }
.sc-del { color: #a3281d; text-decoration: line-through; text-decoration-color: #a3281d; }
.sc-pending { background: #fff3c4; animation: sc-pulse 1.2s ease-in-out infinite; }
@keyframes sc-pulse { 50% { background: #ffe58a; } }
.sc-change-buttons { user-select: none; white-space: nowrap; }
.sc-cm-change-buttons { margin-left: 3px; font-family: Inter, system-ui, sans-serif; }
.sc-cm-del { white-space: pre-wrap; }
.sc-ok, .sc-no {
  display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 18px;
  background: #fff; border-radius: 4px; padding: 0; cursor: pointer; vertical-align: -3px;
}
.sc-ok { border: 1px solid #9cc7ad; color: #1e6b3f; margin-left: 3px; }
.sc-no { border: 1px solid #e3b0ab; color: #a3281d; margin-left: 2px; }
.sc-ok:hover { background: #eef7f1; }
.sc-change-who {
  display: inline-flex; align-items: center; height: 16px; padding: 0 4px; margin-left: 3px;
  border-radius: 4px; vertical-align: 1px; text-transform: uppercase;
  font: 600 10px/1 Inter, system-ui, sans-serif; color: #3d4657; background: #e8ecf2;
}
.sc-change-ai { color: #2453c4; background: #eef2fb; border: 1px solid #c4d1f0; }
.sc-no:hover { background: #fbeceb; }
.sc-change-card {
  position: fixed; z-index: 50; display: flex; align-items: center; gap: 1px; padding: 3px 4px;
  background: #fff; border: 1px solid #d5dbe5; border-radius: 6px;
  box-shadow: 0 2px 8px rgba(20, 30, 50, 0.14); user-select: none;
}
.sc-change-card .sc-change-who { margin-left: 0; margin-right: 2px; }
.sc-change-card .sc-ok, .sc-change-card .sc-no { width: 24px; height: 20px; vertical-align: 0; }
.sc-change-buttons .sc-change-who { cursor: pointer; }
/* The LaTeX view keeps a margin on the right for the card while it has changes. */
/* The spellcheck's wavy line, drawn as a repeated picture: the desktop window's WebKit didn't draw a wavy text-decoration on these words. */
.sc-misspelt { background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='6' height='3'%3E%3Cpath d='M0 2.5 L1.5 0.5 L3 2.5 L4.5 0.5 L6 2.5' fill='none' stroke='%23d93025' stroke-width='0.9'/%3E%3C/svg%3E") repeat-x 0 100% / 6px 3px; padding-bottom: 1px; }
.sc-cm-changes .cm-content { padding-right: 104px !important; }
.cm-content .sc-change-focus { background: rgba(36, 83, 196, 0.07); }
.ProseMirror .sc-change-focus { background: rgba(36, 83, 196, 0.07); box-shadow: 0 0 0 1px rgba(36, 83, 196, 0.06); }

/* Comments (PLAN.md §2.4): cards in a column beside the page (mockup's margin
   cards); the page moves left to make room. The passages' yellow comes from
   comments.js, per comment. */
.sc-word-host { position: relative; }
.sc-with-comments .sc-word-page {
  max-width: min(720px, calc(100% - 296px));
  margin-left: max(0px, calc((100% - 720px - 296px) / 2));
}
/* The LaTeX view's comments (step 8a-2): its card widens and the source narrows. */
.sc-latex-card:has(.sc-with-comments) { max-width: 1156px; }
.cm-scroller.sc-with-comments .cm-content { margin-right: 296px; }
.sc-comment-draft { background-color: rgba(250, 200, 40, 0.5); }
.sc-comments { position: absolute; top: 0; left: 0; width: 0; font: 13px/1.45 Inter, system-ui, sans-serif; color: #1d2433; }
.sc-cmt-card {
  position: absolute; width: 280px; box-sizing: border-box; padding: 10px 12px;
  background: #fff; border: 1px solid #d3d9e4; border-radius: 8px;
  box-shadow: 0 1px 3px rgba(20, 30, 60, 0.08); transition: top 0.12s ease-out;
  display: flex; flex-direction: column; gap: 6px; cursor: default;
}
.sc-cmt-card.sc-cmt-active { border-color: #e0b32e; box-shadow: 0 2px 8px rgba(20, 30, 60, 0.14); z-index: 2; }
.sc-cmt-card.sc-cmt-resolved { opacity: 0.62; }
.sc-cmt-head { display: flex; align-items: center; gap: 6px; min-width: 0; }
.sc-cmt-who {
  flex: none; display: inline-flex; align-items: center; justify-content: center;
  height: 18px; min-width: 18px; padding: 0 4px; border-radius: 4px; box-sizing: border-box;
  font: 600 10px/1 Inter, system-ui, sans-serif; color: #3d4657; background: #e8ecf2;
}
.sc-cmt-ai { color: #2453c4; background: #eef2fb; border: 1px solid #c4d1f0; }
.sc-cmt-name { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sc-cmt-time { margin-left: auto; flex: none; color: #8a93a3; font-size: 12px; }
.sc-cmt-text { white-space: pre-wrap; overflow-wrap: anywhere; }
.sc-cmt-question { color: #5b6475; font-style: italic; overflow-wrap: anywhere; }
.sc-cmt-md { white-space: normal; }
.sc-cmt-md p { margin: 0 0 6px; }
.sc-cmt-md li, .sc-cmt-md li p { margin: 0; }
.sc-cmt-md .sc-answer-math { margin: 4px 0 6px; }
.sc-cmt-md .katex-display { margin: 0; }
.sc-cmt-md p:last-child, .sc-cmt-md ul:last-child, .sc-cmt-md ol:last-child { margin-bottom: 0; }
.sc-cmt-md ul, .sc-cmt-md ol { margin: 0 0 6px; padding-left: 18px; }
.sc-cmt-reply { border-top: 1px solid #edf0f4; padding-top: 6px; display: flex; flex-direction: column; gap: 4px; }
.sc-cmt-state { color: #5b6475; font-size: 12px; }
.sc-cmt-actions, .sc-cmt-row { display: flex; gap: 4px; flex-wrap: wrap; }
.sc-cmt-row { justify-content: flex-end; }
.sc-cmt-card:not(.sc-cmt-active) .sc-cmt-actions,
.sc-cmt-card:not(.sc-cmt-active) .sc-cmt-reply .sc-cmt-btn { display: none; }
.sc-cmt-btn {
  border: 0; background: none; padding: 3px 6px; border-radius: 4px; cursor: pointer;
  font: 500 12px/1.2 Inter, system-ui, sans-serif; color: #2453c4;
}
.sc-cmt-btn:hover { background: #eef2fb; }
.sc-cmt-btn.sc-cmt-quiet { color: #5b6475; }
.sc-cmt-reply .sc-cmt-btn { align-self: flex-start; padding: 1px 4px; }
.sc-cmt-btn.sc-cmt-ok { background: #2453c4; color: #fff; }
.sc-cmt-btn.sc-cmt-ok:disabled { background: #c4cbd8; cursor: default; }
.sc-cmt-box { display: flex; flex-direction: column; gap: 6px; }
.sc-cmt-input {
  width: 100%; box-sizing: border-box; resize: none; overflow: hidden; min-height: 52px;
  border: 1px solid #c4cbd8; border-radius: 6px; padding: 6px 8px;
  font: 13px/1.45 Inter, system-ui, sans-serif; color: #1d2433; outline: none;
}
.sc-cmt-input:focus { border-color: #2453c4; box-shadow: 0 0 0 2px rgba(36, 83, 196, 0.15); }
.sc-cmt-marker {
  position: absolute; width: 22px; height: 22px; padding: 0; border: 1px solid #e0b32e;
  border-radius: 6px; background: #fff7dc; font-size: 12px; line-height: 1; cursor: pointer; z-index: 1;
}

/* Images (Phase 5 step 1), as in the mockup: the image centred, its sizes on the left
   and the column badge on the right when pointed at or selected; the caption under it,
   numbered as the template prints it. */
.ProseMirror { counter-reset: sc-fig sc-tab sc-eq sc-alg sc-fn; }
.sc-figure { counter-increment: sc-fig; margin: 18px 0; text-align: center; }
.sc-fig-imgbox {
  position: relative; display: inline-block; max-width: 100%; vertical-align: top;
  border: 1px solid transparent; border-radius: 4px; cursor: default;
}
.sc-fig-imgbox img { display: block; width: 100%; height: auto; border-radius: 3px; }
.sc-figure:hover .sc-fig-imgbox { border-color: #dde2ea; }
.sc-figure.ProseMirror-selectednode .sc-fig-imgbox { outline: 2px solid #9fbbe8; border-color: transparent; }
.sc-fig-tools, .sc-fig-span {
  position: absolute; top: 8px; display: none; font: 11px Inter, system-ui, sans-serif;
}
.sc-fig-tools { left: 8px; gap: 2px; }
.sc-fig-span { right: 8px; }
.sc-figure:hover .sc-fig-tools, .sc-figure.ProseMirror-selectednode .sc-fig-tools,
.sc-figure:focus-within .sc-fig-tools { display: inline-flex; }
.sc-two-columns .sc-figure:hover .sc-fig-span, .sc-two-columns .sc-figure.ProseMirror-selectednode .sc-fig-span,
.sc-two-columns .sc-figure:focus-within .sc-fig-span { display: inline-block; }
.sc-fig-tools button, .sc-fig-span {
  border: 1px solid #c9d1de; background: #fff; color: #1d2433; border-radius: 12px;
  padding: 3px 10px; cursor: pointer;
}
.sc-fig-tools button { font: inherit; }
.sc-fig-key {
  margin-left: 4px; border: 1px solid #c9d1de; background: #fff; color: #4a5568; border-radius: 12px;
  padding: 3px 8px; font: 11px ui-monospace, SFMono-Regular, Menlo, monospace; outline: none; box-sizing: content-box;
}
.sc-fig-key:focus { border-color: #2f5fd0; color: #1d2433; }
.sc-fig-tools button.sc-fig-chart { margin-right: 4px; }
.sc-fig-tools button:disabled { opacity: 0.5; cursor: default; }
.sc-fig-tools button.on { background: #eef2fb; border-color: #9fbbe8; color: #1a3d94; }
/* Tables (Phase 5 step 3a): the caption above, the template's lines, the bar. */
.sc-table { counter-increment: sc-tab; position: relative; margin: 2px -6px 12px; padding: 4px 6px 6px; border-radius: 4px; }
.sc-table:hover { box-shadow: 0 0 0 1px #e3e8f0; }
.ProseMirror .sc-table.ProseMirror-selectednode { box-shadow: 0 0 0 2px #9fbbe8; }
.sc-table-content { display: flex; flex-direction: column; align-items: center; }
.sc-table-caption { margin: 0 0 6px; font-size: 0.87em; text-align: center; max-width: 100%; }
.sc-table-caption::before {
  content: var(--sc-tab-name, "Table ") counter(sc-tab) var(--sc-tab-sep, ": "); font-weight: 700;
}
.sc-tab-roman .sc-table-caption::before { content: var(--sc-tab-name, "Table ") counter(sc-tab, upper-roman) var(--sc-tab-sep, ": "); }
.sc-tab-break .sc-table-caption::before { display: block; font-weight: 400; }
.sc-tab-caps .sc-table-caption { font-variant: small-caps; }
.sc-table-nocaption .sc-table-caption::after { content: var(--sc-hint-table-caption); color: #9aa3b2; font-variant: normal; }
.sc-tab-break .sc-table-nocaption .sc-table-caption::after { display: block; }
.sc-table table { border-collapse: collapse; margin: 0; font-size: 0.92em; }
.sc-table td, .sc-table th { padding: 3px 9px; vertical-align: top; min-width: 40px; font-weight: 400; border: 0; }
.sc-table td p, .sc-table th p { margin: 0; }
.sc-table [data-align="left"] { text-align: left; }
.sc-table [data-align="center"] { text-align: center; }
.sc-table [data-align="right"] { text-align: right; }
.sc-table[data-lines="grid"] td, .sc-table[data-lines="grid"] th { border: 1px solid #333; }
.sc-table[data-lines="booktabs"] table { border-top: 1.6px solid #222; border-bottom: 1.6px solid #222; }
.sc-table[data-lines="booktabs"] tr:has(> th) + tr:has(> td) > * { border-top: 0.8px solid #222; }
.sc-table[data-lines="booktabs"] tr:has(+ tr > th) > th[colspan]:not([colspan="1"]) { border-bottom: 0.6px solid #222; }
.sc-table[data-lines="rules"] table { border-top: 1px solid #222; border-bottom: 1px solid #222; }
.sc-table[data-lines="rules"] tr:has(> th) + tr:has(> td) > * { border-top: 1px solid #222; }
.sc-table[data-lines="rules"] tr:has(+ tr > th) > th[colspan]:not([colspan="1"]) { border-bottom: 1px solid #222; }
.sc-table [colspan]:not([colspan="1"]) { text-align: center; }
.sc-table [rowspan]:not([rowspan="1"]) { vertical-align: middle; }
.sc-table:not([data-can-merge]) .sc-table-merge, .sc-table:not([data-can-split]) .sc-table-split { opacity: 0.45; }
.sc-table .selectedCell { background: #e3ebfa; }
.sc-table.ProseMirror-selectednode table { outline: 2px solid #9fbbe8; }
/* The bar has a line of its own above the caption, kept when hidden (no jumps). */
.sc-table-tools {
  display: flex; visibility: hidden; align-items: center; gap: 6px; flex-wrap: nowrap; margin-bottom: 6px;
  font: 11px Inter, system-ui, sans-serif;
}
.sc-table:hover .sc-table-tools, .sc-table.sc-table-active .sc-table-tools,
.sc-table:focus-within .sc-table-tools, .sc-table.ProseMirror-selectednode .sc-table-tools { visibility: visible; }
.sc-table-group { display: inline-flex; gap: 2px; }
.sc-table-tools button {
  border: 1px solid #c9d1de; background: #fff; color: #1d2433; border-radius: 12px; padding: 3px 9px;
  cursor: pointer; font: inherit; white-space: nowrap;
}
.sc-table-tools .sc-table-icon { padding: 2px 7px; display: inline-flex; align-items: center; }
.sc-table-tools .sc-fig-key { margin-left: 0; min-width: 10ch; flex-shrink: 1; }
.sc-table-tools .sc-table-span { position: static; display: none; margin-left: auto; }
.sc-two-columns .sc-table-tools .sc-table-span { display: inline-block; }
.sc-table[data-column-align="left"] .sc-table-align[data-align="left"],
.sc-table[data-column-align="center"] .sc-table-align[data-align="center"],
.sc-table[data-column-align="right"] .sc-table-align[data-align="right"] {
  background: #eef2fb; border-color: #9fbbe8; color: #1a3d94;
}
.sc-table-pick { padding: 10px; width: auto; }
.sc-table-pick-grid { display: grid; grid-template-columns: repeat(8, 18px); gap: 3px; }
.sc-table-pick-cell { width: 18px; height: 18px; border: 1px solid #c9d1de; border-radius: 2px; background: #fff; cursor: pointer; }
.sc-table-pick-cell.on { background: #dbe6fb; border-color: #6f93dd; }
.sc-table-pick-size { margin-top: 8px; font: 12px Inter, system-ui, sans-serif; color: #4a5568; text-align: center; }
.sc-fig-missing { display: none; }
.sc-fig-gone img { display: none; }
.sc-fig-gone .sc-fig-missing {
  display: block; padding: 40px 16px; min-width: 260px; background: #fbeceb; border: 1px solid #e3b0ab;
  border-radius: 4px; color: #7c1d14; font: 13px Inter, system-ui, sans-serif;
}
.sc-fig-caption { margin: 8px 0 0; font-size: 0.87em; text-align: center; }
/* A template with captions above figures, or below tables (step 7a-2b-2). */
.sc-fig-above .sc-figure { display: flex; flex-direction: column; align-items: center; }
.sc-fig-above .sc-fig-caption { order: -1; margin: 0 0 8px; }
.sc-tab-below .sc-table-caption { order: 1; margin: 6px 0 0; }
.sc-fig-caption::before {
  content: var(--sc-fig-name, "Figure ") counter(sc-fig) var(--sc-fig-sep, ": "); font-weight: 700;
}
.sc-fig-caption.sc-fig-empty::after {
  content: var(--sc-hint-caption); color: #8a93a3; pointer-events: none;
}

/* LaTeX blocks inside the Word view. */
.sc-latex-block {
  background: #f7f8fa; border: 1px solid #dde2ea; border-radius: 4px; padding: 8px 12px; margin: 0 0 14px;
}
.sc-latex-label { font: 11px Inter, system-ui, sans-serif; color: #5b6475; margin-bottom: 4px; }
.sc-latex-block pre { margin: 0; white-space: pre-wrap; font: 13px/1.6 "JetBrains Mono", ui-monospace, monospace; }
/* Inline LaTeX pieces (step 10b-3): maths typeset in the line, a command as a small
   monospace chip. */
.sc-latex-inline { white-space: nowrap; }
.sc-piece {
  font: 0.8em/1.2 "JetBrains Mono", ui-monospace, monospace; color: #3d4658;
  background: #eef1f6; border: 1px solid #dde2ea; border-radius: 4px; padding: 0 3px;
}
.sc-latex-inline.ProseMirror-selectednode .sc-piece, .sc-latex-inline.ProseMirror-selectednode .sc-piece-math {
  outline: 2px solid #9fbbe8; border-radius: 4px;
}
ins .sc-piece { background: #dff3e4; border-color: #a8d5b5; }
/* Footnotes (Phase 5 step 7a): a raised number in the text, counted in order (one
   pending deletion isn't: the PDF leaves it out), its text in a box under it. */
.sc-footnote { position: relative; white-space: nowrap; }
.sc-fn-num {
  vertical-align: super; font-size: 0.7em; line-height: 1; padding: 0 2px; margin: 0 1px;
  color: #1a3d94; border-radius: 3px; cursor: pointer; font-family: Inter, system-ui, sans-serif;
}
.sc-fn-num::before { counter-increment: sc-fn; content: counter(sc-fn); }
.sc-fn-num:hover { background: #eef2fb; }
.sc-footnote.sc-fn-selected > .sc-fn-num { outline: 2px solid #9fbbe8; }
ins .sc-fn-num, .sc-ins .sc-fn-num { background: #dff1e5; color: #1e6b3f; }
del .sc-fn-num::before, .sc-del .sc-fn-num::before { counter-increment: none; content: "∗"; }
del .sc-fn-num, .sc-del .sc-fn-num { color: #a3281d; text-decoration: line-through; }
.sc-fn-box {
  position: absolute; left: -8px; top: calc(100% + 4px); z-index: 30; display: block;
  width: 340px; white-space: normal; text-align: left; text-indent: 0; text-decoration: none;
  background: #fff; border: 1px solid #c9d1de; border-radius: 6px; box-shadow: 0 4px 14px rgba(20, 30, 50, 0.14);
  padding: 6px 10px 8px; font: 13px/1.5 Inter, system-ui, sans-serif; color: #1d2433; cursor: text;
}
.sc-fn-head { display: block; font-size: 11px; color: #5b6475; margin-bottom: 2px; user-select: none; }
.sc-fn-box .ProseMirror, .ProseMirror-hideselection .sc-fn-box .ProseMirror { caret-color: #1d2433; }
.sc-fn-box .ProseMirror { counter-reset: none; outline: none; min-height: 1.5em; white-space: pre-wrap; }
.sc-fn-box .ProseMirror:empty::before, .sc-fn-box .ProseMirror > :only-child:empty::before { content: ""; }

/* The footnotes listed at the end of the Word view (step 7a-2), read only. */
.sc-fn-list {
  border-top: 1px solid #dde2ea; margin: 26px 0 14px; padding-top: 8px;
  font: 13px/1.5 Inter, system-ui, sans-serif; color: #3d4658; white-space: normal; user-select: text;
}
.sc-fn-list-head { font-size: 11px; color: #5b6475; margin-bottom: 4px; user-select: none; }
.sc-fn-row { display: flex; gap: 8px; padding: 1px 4px; border-radius: 4px; cursor: pointer; }
.sc-fn-row:hover { background: #f1f4f9; }
.sc-fn-row-num { min-width: 1.2em; text-align: right; color: #1a3d94; font-size: 0.85em; padding-top: 1px; }
.sc-fn-row-ins .sc-fn-row-text { background: #dff1e5; text-decoration: underline; text-decoration-color: #2e7d4f; }
.sc-fn-row-del, .sc-fn-row-del .sc-fn-row-num { color: #a3281d; text-decoration: line-through; }
.sc-fn-row-empty { color: #8a93a3; font-style: italic; }

/* Citation chips (step 1b), as in the mockup; pending ones green or struck. */
.sc-cite {
  border: 1px solid #b9c7ea; background: #eef2fb; color: #1a3d94; border-radius: 4px;
  padding: 0 4px; font-size: 0.92em; line-height: 1.4; cursor: default;
}
.sc-cite.sc-cite-missing { border-color: #e3b0ab; background: #fbeceb; color: #7c1d14; }
/* Cross-references (Phase 5 step 2a): the name and number in a chip, red when its
   target is gone. */
.sc-xref {
  border: 1px solid #c7d3c0; background: #f1f6ee; color: #2e5a1e; border-radius: 4px;
  padding: 0 4px; font-size: 0.92em; line-height: 1.4; cursor: pointer; white-space: nowrap;
}
.sc-xref.sc-xref-missing { border-color: #e3b0ab; background: #fbeceb; color: #7c1d14; }
.sc-latex-inline.ProseMirror-selectednode .sc-xref { outline: 2px solid #9fbbe8; }
ins .sc-xref { background: #dff1e5; border-color: #9cc7ad; }
del .sc-xref { text-decoration: line-through; }
/* Superscript styles (Nature, AMA…; step 6a): the chip raised, as the PDF prints it. */
.sc-cite.sc-cite-sup { vertical-align: super; font-size: 0.7em; line-height: 1; padding: 0 3px; }
.sc-latex-inline.ProseMirror-selectednode .sc-cite { outline: 2px solid #9fbbe8; }
ins .sc-cite { background: #dff1e5; border-color: #9cc7ad; color: #1e6b3f; }
del .sc-cite, .sc-del .sc-cite { text-decoration: line-through; }
/* The References section (step 2): the heading in the section-heading style, the list
   drawn by citeproc, read-only. */
/* The Assets tab (Phase 5 step 5a): groups of rows, as the mockup's cards. */
.sc-assets-host { flex: 1; overflow-y: auto; padding: 10px 14px 16px; font: 13px Inter, system-ui, sans-serif; color: #1d2433; }
.sc-assets-empty { color: #5b6475; text-align: center; padding-top: 36px; }
.sc-assets-group { font-size: 12px; font-weight: 600; color: #5b6475; margin: 12px 0 6px; }
.sc-assets-group:first-child { margin-top: 2px; }
.sc-asset-row { display: flex; gap: 10px; align-items: flex-start; background: #fff; border: 1px solid #dde2ea; border-radius: 8px; padding: 8px 10px; margin-bottom: 6px; cursor: pointer; }
.sc-asset-row:hover { border-color: #9fbde8; }
.sc-asset-thumb { flex: 0 0 44px; height: 36px; display: flex; align-items: center; justify-content: center; border: 1px solid #e6eaf0; border-radius: 4px; background: #f7f8fa; color: #5b6475; overflow: hidden; }
.sc-asset-thumb img { max-width: 100%; max-height: 100%; object-fit: contain; }
.sc-asset-thumb-equation { flex-basis: auto; min-width: 44px; max-width: 60%; padding: 0 6px; font-size: 12px; color: #1d2433; background: #fff; justify-content: flex-start; }
.sc-asset-body { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.sc-asset-top, .sc-asset-bottom { display: flex; align-items: baseline; gap: 6px; min-width: 0; }
.sc-asset-label { font-weight: 600; white-space: nowrap; }
.sc-asset-caption { flex: 1; min-width: 0; font: inherit; color: inherit; border: 1px solid transparent; border-radius: 4px; padding: 1px 4px; background: none; outline: none; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
input.sc-asset-caption:hover, input.sc-asset-key:hover { border-color: #d3d9e4; }
input.sc-asset-caption:focus, input.sc-asset-key:focus { border-color: #7aa2e0; box-shadow: 0 0 0 2px #e3ecfa; background: #fff; cursor: text; }
.sc-asset-fixed { cursor: pointer; }
.sc-asset-bottom { font-size: 12px; color: #5b6475; }
.sc-asset-key { font: 12px "JetBrains Mono", ui-monospace, monospace; color: #3d4658; border: 1px solid transparent; border-radius: 4px; padding: 0 4px; background: none; outline: none; width: 14ch; min-width: 0; }
.sc-asset-key::placeholder { color: #b6bdca; }
.sc-asset-uses { margin-left: auto; white-space: nowrap; }
.sc-asset-uses.none { color: #a0a8b8; }
.sc-asset-uses.warn { color: #a35a00; }
.sc-asset-row { position: relative; }
.sc-asset-remove { position: absolute; top: 4px; right: 4px; display: none; align-items: center; justify-content: center; width: 22px; height: 22px; border: 0; border-radius: 4px; background: none; color: #5b6475; cursor: pointer; }
.sc-asset-row:hover .sc-asset-remove, .sc-asset-remove:focus-visible { display: inline-flex; }
.sc-asset-remove:hover { background: #fbeceb; color: #a3281d; }
.sc-asset-file { cursor: default; }
.sc-asset-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sc-asset-actions { display: inline-flex; align-items: center; gap: 4px; margin-left: auto; flex-wrap: wrap; justify-content: flex-end; }
.sc-asset-actions .btn { font: 12px Inter, system-ui, sans-serif; padding: 1px 8px; min-height: 22px; border: 1px solid #d3d9e4; border-radius: 6px; background: #fff; color: #1d2433; cursor: pointer; }
.sc-asset-actions .btn:hover { background: #eef4fd; border-color: #9fbde8; }
.sc-asset-delete, .sc-asset-delete-yes { color: #a3281d !important; }
.sc-asset-askbar { display: flex; align-items: center; gap: 8px; margin-top: 6px; padding-top: 6px; border-top: 1px solid #e3e8f0; }
.sc-asset-ask { font-size: 12px; color: #1d2433; flex: 1; }
/* The chart dialog (Phase 5 step 6a-1): a card as the app's dialogs (q-card p-6), the
   app's buttons (.btn, .pri), dropdown (.sc-dropdown), switch (.sc-viewswitch), and
   fields and checkboxes as the dialogs' (Quasar outlined, dense). */
.sc-chart-backdrop { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.4); z-index: 3050; display: flex; align-items: center; justify-content: center; font: 13px Inter, system-ui, sans-serif; color: #1d2433; }
.sc-chart-dialog { position: relative; background: #fff; border-radius: 4px; box-shadow: 0 1px 5px rgba(0, 0, 0, 0.2), 0 2px 2px rgba(0, 0, 0, 0.14), 0 3px 1px -2px rgba(0, 0, 0, 0.12); padding: 24px; width: min(1040px, 94vw); max-height: 90vh; display: flex; flex-direction: column; gap: 12px; }
.sc-chart-title { margin: 0; font-size: 18px; font-weight: 600; }
.sc-chart-close { position: absolute; top: 14px; right: 14px; border: none; background: none; cursor: pointer; color: #5b6475; padding: 4px; border-radius: 4px; display: flex; }
.sc-chart-close:hover { background: #f3f5f9; }
.sc-chart-body { display: flex; gap: 24px; min-height: 0; flex: 1; }
.sc-chart-left { flex: 1 1 52%; min-width: 0; display: flex; flex-direction: column; gap: 8px; }
.sc-chart-right { flex: 1 1 48%; min-width: 0; display: flex; flex-direction: column; gap: 10px; }
.sc-chart-hint { color: #5b6475; font-size: 12px; }
.sc-chart-gridbox { overflow: auto; max-height: 52vh; border: 1px solid rgba(0, 0, 0, 0.24); border-radius: 4px; }
.sc-chart-grid { border-collapse: collapse; }
.sc-chart-grid th, .sc-chart-grid td { border: 1px solid #e3e8f0; padding: 0; }
.sc-chart-grid th { position: sticky; top: 0; background: #f3f5f9; z-index: 1; }
.sc-chart-grid input { width: 104px; border: none; outline: none; padding: 5px 7px; font: inherit; color: inherit; background: transparent; }
.sc-chart-grid input.sc-chart-head { font-weight: 600; }
.sc-chart-grid input:focus { box-shadow: inset 0 0 0 2px var(--sc-accent, #2453c4); }
.sc-chart-grid input.text { background: #fdecc8; }
.sc-chart-grid input.read { background: #fff6e0; }
.sc-chart-grid input.log { background: #fdecc8; }
.sc-chart-more { align-self: flex-start; border: none; background: none; padding: 0; font: 12px Inter, system-ui, sans-serif; color: var(--sc-accent, #2453c4); cursor: pointer; }
.sc-chart-more:hover { text-decoration: underline; }
.sc-chart-moreopts { display: flex; flex-direction: column; gap: 10px; }
.sc-chart-logs { display: flex; gap: 16px; }
.sc-chart-errorsfield { align-items: flex-start; }
.sc-chart-errors { display: flex; flex-wrap: wrap; gap: 6px 14px; font-size: 12px; }
.sc-chart-moreopts .sc-viewswitch { align-self: flex-start; margin: 0; }
.sc-chart-rownum, .sc-chart-corner { background: #f3f5f9; color: #8a93a5; font-size: 11px; text-align: right; padding: 0 6px !important; min-width: 28px; }
.sc-chart-gridbuttons { display: flex; gap: 6px; flex-wrap: wrap; }
.sc-chart-dialog .btn.sc-chart-small { min-height: 30px; padding: 4px 10px; }
.sc-chart-dialog .btn:disabled, .sc-chart-dialog .pri:disabled { opacity: 0.55; cursor: default; }
.sc-chart-summary { align-self: flex-start; border: none; background: none; padding: 0; font: 12px Inter, system-ui, sans-serif; color: #5b6475; cursor: pointer; text-align: left; }
.sc-chart-summary.warn { color: #9a5b00; }
.sc-chart-summary:hover { text-decoration: underline; }
.sc-chart-kinds { align-self: flex-start; margin: 0; }
/* The dialog's switches: a segmented control, the choice shown. */
.sc-chart-dialog .sc-viewswitch { gap: 0; border: 1px solid rgba(0, 0, 0, 0.18); border-radius: 4px; overflow: hidden; align-self: flex-start; margin: 0; flex-wrap: wrap; }
.sc-chart-kind { border: none; background: #fff; padding: 4px 10px; font: 12px Inter, system-ui, sans-serif; color: #5b6475; cursor: pointer; }
.sc-chart-kind + .sc-chart-kind { border-left: 1px solid rgba(0, 0, 0, 0.12); }
.sc-chart-kind:hover { background: #f3f5f9; color: #1d2433; }
.sc-chart-kind.on { background: #e8eefb; color: var(--sc-accent, #2453c4); font-weight: 600; }
.sc-chart-field { display: flex; align-items: center; gap: 10px; }
.sc-chart-label { width: 64px; flex: none; color: #5b6475; font-size: 12px; }
.sc-chart-field .sc-dropdown { flex: 1; min-width: 0; }
.sc-chart-input { flex: 1; min-width: 0; height: 32px; font: 13px Inter, system-ui, sans-serif; color: #1d2433; padding: 0 10px; border: 1px solid rgba(0, 0, 0, 0.24); border-radius: 4px; background: #fff; outline: none; }
.sc-chart-input:hover { border-color: #000; }
.sc-chart-input:focus { border-color: var(--sc-accent, #2453c4); box-shadow: inset 0 0 0 1px var(--sc-accent, #2453c4); }
.sc-chart-input::placeholder { color: #8a93a5; }
.sc-chart-series { display: flex; flex-wrap: wrap; gap: 4px 14px; }
.sc-chart-check { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; cursor: pointer; }
.sc-chart-check input { width: 16px; height: 16px; margin: 0; accent-color: var(--sc-accent, #2453c4); cursor: pointer; }
.sc-chart-preview { border: 1px solid var(--sc-line, #dde2ea); border-radius: 4px; padding: 8px; background: #fff; display: flex; justify-content: center; min-height: 160px; }
.sc-chart-preview img { width: 100%; max-width: 420px; height: auto; }
.sc-chart-preview img:not([src]) { display: none; }
.sc-chart-status { font-size: 12px; color: #5b6475; min-height: 16px; }
.sc-chart-status.warn { color: var(--sc-danger, #c50f1f); }
.sc-chart-question { border: 1px solid #f0c36d; background: #fff8e8; border-radius: 4px; padding: 10px 12px; display: flex; flex-direction: column; gap: 8px; }
.sc-chart-qtext { font-weight: 600; }
.sc-chart-choices { display: flex; gap: 8px; flex-wrap: wrap; }
.sc-chart-choice { display: flex; flex-direction: column; align-items: flex-start; gap: 6px; border: 1px solid rgba(0, 0, 0, 0.24); border-radius: 4px; background: #fff; padding: 6px 10px; font: 13px Inter, system-ui, sans-serif; color: #1d2433; cursor: pointer; text-align: left; max-width: 100%; }
.sc-chart-choice:hover { border-color: var(--sc-accent, #2453c4); }
.sc-chart-choicelabel { font-weight: 600; }
.sc-chart-minitable { border-collapse: collapse; font-size: 11px; }
.sc-chart-minitable td { border: 1px solid #e3e8f0; padding: 1px 5px; max-width: 90px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sc-chart-importline { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; font-size: 12px; }
.sc-chart-filename { font-weight: 600; max-width: 200px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sc-chart-importfield { display: inline-flex; align-items: center; gap: 6px; }
.sc-chart-importlabel { color: #5b6475; }
.sc-chart-dialog .sc-dropdown.sc-chart-importdrop { min-height: 28px; height: 28px; width: auto; min-width: 84px; }
.sc-chart-importnote { color: #9a5b00; }
.sc-chart-footer { display: flex; justify-content: flex-end; gap: 8px; }
.sc-refs-section { position: relative; }
.sc-refs-section { border-radius: 4px; }
.sc-refs-heading { text-align: var(--sc-align-h1, left); }
.sc-refs-section:hover { box-shadow: 0 0 0 1px #dde2ea; }
.sc-refs-section:hover > .sc-field-tag { display: inline-flex; }
.sc-refs-list { font-size: 0.88em; line-height: 1.35; cursor: default; user-select: text; }
.sc-ref-entry { padding: 1px 4px; margin: 0 -4px 4px; border-radius: 3px; cursor: pointer; }
.sc-ref-entry:hover { background: #f2f4f8; }
.sc-ref-entry .csl-entry { display: flex; gap: 0.6em; }
.sc-ref-entry .csl-left-margin { flex: none; min-width: 2.2em; }
.sc-ref-entry .csl-right-inline { flex: 1; min-width: 0; }
.sc-ref-entry.sc-ref-inserted { background: #dff1e5; color: #1e6b3f; }
.sc-ref-entry.sc-ref-deleted { text-decoration: line-through; color: #8a3b33; }
.sc-refs-add button[aria-disabled="true"] { opacity: 0.55; cursor: default; }
.sc-refs-add button[aria-disabled="true"]:hover { background: none; }
del .sc-piece, .sc-del .sc-piece { text-decoration: line-through; }

/* Equations and code drawn as in the paper (step 10b-2): no card; a pending change
   gives a green bar and its source with ✓ / ✕ under it. */
.sc-latex-render { position: relative; margin: 0 0 14px; padding: 2px 0; border-radius: 4px; cursor: default; }
.sc-latex-render:hover, .sc-latex-render.ProseMirror-selectednode { box-shadow: 0 0 0 1px #d3d9e4; }
.sc-render-tag {
  display: none; position: absolute; right: 0; top: -1.5em; z-index: 2; padding: 1px 6px;
  font: 11px Inter, system-ui, sans-serif; color: #5b6475; background: #f7f8fa;
  border: 1px solid #dde2ea; border-radius: 4px; pointer-events: none;
}
.sc-latex-render:hover .sc-render-tag, .sc-latex-render.ProseMirror-selectednode .sc-render-tag { display: block; }
.sc-render-pending { padding-left: 10px; border-left: 3px solid #3c9a5f; border-radius: 0; }
.sc-render-buttons { margin-top: 4px; }
/* The outline pane (step 11): the colours of the mockup's panels. */
.sc-outline { flex: 1 1 auto; min-height: 0; overflow-y: auto; padding: 8px 8px 24px; box-sizing: border-box; font: 13px/1.35 Inter, system-ui, sans-serif; color: #1d2433; }
.sc-outline-empty { color: #8a93a3; padding: 4px 8px; }
.sc-outline-item { border-radius: 6px; padding: 3px 6px 3px 4px; margin: 1px 0; }
.sc-outline-item.current { background: #e6edfb; }
.sc-outline-item.current .sc-outline-name { color: #2453c4; font-weight: 600; }
.sc-outline-line { display: flex; align-items: center; gap: 4px; min-width: 0; }
.sc-outline-toggle { flex: 0 0 18px; width: 18px; height: 18px; display: flex; align-items: center; justify-content: center; border: 0; border-radius: 4px; background: none; padding: 0; color: #5b6475; cursor: pointer; }
.sc-outline-toggle:hover { background: #e6eaf2; }
.sc-outline-toggle:disabled { visibility: hidden; }
.sc-outline-name { flex: 1 1 auto; min-width: 0; text-align: left; border: 0; background: none; padding: 2px 0; font: inherit; color: inherit; cursor: pointer; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sc-outline-name:hover { color: #2453c4; }
.sc-outline-words { flex: 0 0 auto; color: #8a93a3; font-size: 11px; font-variant-numeric: tabular-nums; }
.sc-outline .sc-dropdown.sc-outline-role { height: 26px; margin: 3px 0 3px 22px; max-width: calc(100% - 22px); min-width: 150px; font-size: 12px; padding: 0 4px 0 8px; }
.sc-outline .sc-outline-role.auto .sc-dropdown-text { color: #8a93a3; }
.sc-outline-menu { min-width: 190px; }
.sc-outline-hint { margin: 0 0 3px 22px; font-size: 11px; color: #c0392b; }
.sc-outline .sc-outline-custom.invalid { border-color: #c0392b; border-bottom-color: #c0392b; box-shadow: inset 0 -1px 0 #c0392b; }
.sc-outline-menu .sc-cm-icon { width: 16px; height: 16px; display: flex; }
.sc-render-source { margin: 6px 0 0; white-space: pre-wrap; font: 12px/1.5 "JetBrains Mono", ui-monospace, monospace; color: #5b6475; }
.sc-render-math { display: flex; align-items: center; }
/* Equations (step 4a-1): their numbers counted in page order, as the PDF numbers them;
   the box under an equation to type its LaTeX. */
.sc-eqno::before { counter-increment: sc-eq; content: "(" counter(sc-eq) ")"; }
/* A line's number turned off or on by a click, in an align (step 4a-5). */
.sc-equation .sc-eqno-off::before { content: "( )"; color: #b6bdca; }
.sc-equation:not(:hover):not(.ProseMirror-selectednode) .sc-eqno-off { visibility: hidden; }
.sc-equation .sc-render-math-body .katex-tag:has(.sc-eqno), .sc-equation .sc-render-math-body .katex-tag:has(.sc-eqno-off) { cursor: pointer; }
.sc-eq-lines[hidden], .sc-eq-number[hidden] { display: none; }
.sc-equation { cursor: pointer; }
.sc-eq-empty .sc-render-math-body::before { content: var(--sc-hint-equation); color: #8a93a5; font: italic 14px Inter, system-ui, sans-serif; position: absolute; left: 50%; transform: translateX(-50%); margin-top: 0.9em; }
.sc-eq-empty .sc-render-math-body { position: relative; min-height: 2.4em; }
.sc-eq-unread { color: #a3281d; }
.sc-eq-box { display: none; margin: 4px 0 2px; padding: 6px 8px 8px; border: 1px solid #d3d9e4; border-radius: 6px; background: #f7f9fc; font: 12px Inter, system-ui, sans-serif; }
.sc-eq-box.open { display: block; }
.sc-eq-head { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; margin-bottom: 4px; color: #5b6475; }
.sc-eq-head > * { flex-shrink: 0; }
.sc-eq-title { font-weight: 600; }
.sc-eq-hint { margin-left: auto; color: #8a93a5; }
.sc-eq-number { display: inline-flex; align-items: center; gap: 4px; font: inherit; color: #5b6475; background: #fff; border: 1px solid #d3d9e4; border-radius: 10px; padding: 1px 8px; cursor: pointer; }
.sc-eq-number.on { color: #1f5fbf; border-color: #9fbde8; background: #eef4fd; }
.sc-eq-input { width: 100%; box-sizing: border-box; resize: vertical; font: 13px/1.5 "JetBrains Mono", ui-monospace, monospace; color: #1d2433; border: 1px solid #d3d9e4; border-radius: 4px; padding: 6px 8px; background: #fff; outline: none; }
.sc-eq-input:focus { border-color: #7aa2e0; box-shadow: 0 0 0 2px #e3ecfa; }
.sc-eq-error { color: #a3281d; margin-top: 4px; }
.sc-eq-modes { display: inline-flex; border: 1px solid #d3d9e4; border-radius: 10px; overflow: hidden; background: #fff; }
.sc-eq-mode { font: inherit; color: #5b6475; background: none; border: 0; padding: 1px 8px; cursor: pointer; }
.sc-eq-mode + .sc-eq-mode { border-left: 1px solid #d3d9e4; }
.sc-eq-mode.on { color: #1f5fbf; background: #eef4fd; }
.sc-eq-mode:disabled { color: #b6bdca; cursor: default; }
.sc-eq-visual { display: block; width: 100%; box-sizing: border-box; font-size: 18px; color: #1d2433; border: 1px solid #d3d9e4; border-radius: 4px; padding: 4px 8px; background: #fff; }
.sc-eq-visual:focus-within { border-color: #7aa2e0; box-shadow: 0 0 0 2px #e3ecfa; }
.sc-eq-visual[hidden], .sc-eq-input[hidden] { display: none; }
/* A field per line (step 4a-6), stacked. */
.sc-eq-visual-lines { display: flex; flex-direction: column; gap: 4px; }
.sc-eq-visual-lines[hidden] { display: none; }
/* Its keyboard and menu icons on the line being typed in only (the first while none is). */
.sc-eq-visual-lines .sc-eq-visual::part(virtual-keyboard-toggle), .sc-eq-visual-lines .sc-eq-visual::part(menu-toggle) { visibility: hidden; }
.sc-eq-visual-lines .sc-eq-visual:focus-within::part(virtual-keyboard-toggle), .sc-eq-visual-lines .sc-eq-visual:focus-within::part(menu-toggle),
.sc-eq-visual-lines:not(:focus-within) .sc-eq-visual:first-child::part(virtual-keyboard-toggle), .sc-eq-visual-lines:not(:focus-within) .sc-eq-visual:first-child::part(menu-toggle) { visibility: visible; }
.sc-eq-mode { white-space: nowrap; }
.sc-mathkb { display: inline-flex; align-items: center; vertical-align: middle; margin-left: 6px; padding: 0 4px; height: 18px; color: #5b6475; background: #fff; border: 1px solid #d3d9e4; border-radius: 4px; cursor: pointer; }
.sc-mathkb:hover { color: #1f5fbf; border-color: #9fbde8; }
.sc-mathkb.on { color: #1f5fbf; border-color: #9fbde8; background: #eef4fd; }
.sc-eq-head .sc-eq-key { margin-left: 0; min-width: 10ch; }
.sc-xref-math { font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 12px; }
.sc-eq-error:empty { display: none; }
.ProseMirror .sc-latex-render.sc-block-del .sc-render-math { opacity: 0.45; }
.sc-render-pending.sc-block-del { border-left-color: #a3281d; }
.sc-render-math-body { flex: 1; overflow-x: auto; }
.sc-render-math-body .katex-display { margin: 0.4em 0; }
.sc-render-label { font: 11px Inter, system-ui, sans-serif; color: #8a93a5; margin-left: 12px; white-space: nowrap; }
.sc-render-caption { font-size: 0.9em; margin-bottom: 4px; }
.sc-render-code pre {
  margin: 0; padding: 6px 10px; background: #fafbfc; border-top: 1px solid #e3e7ee; border-bottom: 1px solid #e3e7ee;
  font: 12.5px/1.55 "JetBrains Mono", ui-monospace, monospace; color: #1d2433; overflow-x: auto; counter-reset: sc-line;
}
.sc-render-code code { display: block; white-space: pre; }
.sc-render-code pre.sc-numbered code::before {
  counter-increment: sc-line; content: counter(sc-line); display: inline-block; width: 2.2em;
  margin-right: 0.8em; text-align: right; color: #a0a8b8;
}
.sc-render-code .hljs-keyword, .sc-render-code .hljs-built_in, .sc-render-code .hljs-literal { color: #7a3e9d; }
.sc-render-code .hljs-string, .sc-render-code .hljs-regexp { color: #2f7d4f; }
.sc-render-code .hljs-comment { color: #8a93a5; font-style: italic; }
.sc-render-code .hljs-number { color: #b0582a; }
.sc-render-code .hljs-title, .sc-render-code .hljs-function .hljs-title { color: #2459a8; }
/* Algorithms (step 10b-2b): rules above and below the caption and the lines, as the
   ruled style prints them. */
.sc-render-algorithm { border-top: 1.5px solid #1d2433; border-bottom: 1.5px solid #1d2433; font-size: 0.95em; }
.sc-alg-head { display: flex; align-items: baseline; gap: 0.3em; padding: 3px 0; border-bottom: 1px solid #1d2433; }
.sc-alg-head .sc-render-label { margin-left: auto; }
/* Algorithms (Phase 5 step 4c-1): numbered as the PDF numbers them; the box's caption,
   step buttons and steps. */
/* A block selected whole (an equation, an algorithm, a figure) hides the editor's caret
   and selection (ProseMirror-hideselection); the fields in its box keep theirs. */
.ProseMirror-hideselection input, .ProseMirror-hideselection textarea, .ProseMirror-hideselection .sc-alg-field, .ProseMirror-hideselection .sc-fn-box { caret-color: #1d2433; }
.ProseMirror-hideselection input::selection, .ProseMirror-hideselection textarea::selection, .ProseMirror-hideselection .sc-alg-field::selection, .ProseMirror-hideselection .sc-alg-field *::selection, .ProseMirror-hideselection .sc-fn-box *::selection { background: #b4d2fb; }
.sc-algno::before { counter-increment: sc-alg; content: " " counter(sc-alg); }
.sc-block-del .sc-algno::before { counter-increment: none; content: ""; }
.sc-algorithm { cursor: pointer; }
.sc-alg-box[hidden] { display: none !important; }
.sc-alg-caption-input { flex: 1; min-width: 12ch; font: 13px Inter, system-ui, sans-serif; color: #1d2433; border: 1px solid #d3d9e4; border-radius: 4px; padding: 2px 6px; background: #fff; outline: none; }
.sc-alg-caption-input:focus, .sc-alg-steps:focus { border-color: #7aa2e0; box-shadow: 0 0 0 2px #e3ecfa; }
.sc-alg-buttons { display: flex; flex-wrap: wrap; gap: 4px; margin: 6px 0; }
.sc-alg-step { font: 12px Inter, system-ui, sans-serif; color: #1d2433; background: #fff; border: 1px solid #d3d9e4; border-radius: 10px; padding: 1px 9px; cursor: pointer; }
.sc-alg-step:hover { background: #eef4fd; border-color: #9fbde8; }
.sc-alg-step:disabled { color: #b6bdca; cursor: default; background: #fff; border-color: #e3e7ee; }
/* The step editor (step 4c-3a): a row per step, keywords in bold, fields for the
   rest; a comment field at the row's end, shown on its row's focus or when filled. */
.sc-alg-rows { border: 1px solid #d3d9e4; border-radius: 4px; background: #fff; padding: 4px 6px; font: 13px/1.6 Inter, system-ui, sans-serif; color: #1d2433; }
.sc-alg-rows[hidden], .sc-alg-steps[hidden] { display: none; }
.sc-alg-rows:focus-within { border-color: #7aa2e0; box-shadow: 0 0 0 2px #e3ecfa; }
.sc-alg-row { display: flex; align-items: baseline; gap: 0.35em; }
.sc-alg-no { flex: 0 0 2.2em; text-align: right; color: #8a93a5; font-size: 0.9em; }
.sc-alg-kw { white-space: nowrap; }
.sc-alg-r-end .sc-alg-kw { color: #5b6475; }
.sc-alg-indent { flex: none; }
.sc-alg-field, .sc-alg-cmt { font: inherit; color: inherit; border: 0; border-bottom: 1px dashed transparent; background: none; outline: none; padding: 0 2px; min-width: 0; }
.sc-alg-field { flex: 1; min-height: 1.6em; white-space: pre-wrap; word-break: break-word; cursor: text; }
.sc-alg-field.sc-alg-cond { flex: 0 1 auto; min-width: 2ch; }
.sc-alg-field.sc-alg-cond:empty { min-width: 9ch; }
.sc-alg-field:empty::before { content: attr(data-placeholder); color: #b6bdca; pointer-events: none; }
/* Maths in a step (step 4c-3b): typeset in place, a tint while it is typed in. */
.sc-alg-mathbox { display: inline-block; }
.sc-alg-math { display: inline-block; vertical-align: baseline; font-size: 1.2em; padding: 0; margin: 0; border: 0; border-radius: 3px; background: transparent; min-width: 0.8em; }
.sc-alg-math::part(content) { padding: 0 1px; }
.sc-alg-math:focus-within { background: #e3ecfa; outline: none; }
.sc-alg-math::part(virtual-keyboard-toggle), .sc-alg-math::part(menu-toggle) { display: none; }
.sc-alg-math:focus-within::part(virtual-keyboard-toggle) { display: flex; }
.sc-alg-field:hover, .sc-alg-cmt:hover { border-bottom-color: #d3d9e4; }
.sc-alg-field:focus, .sc-alg-cmt:focus { border-bottom-color: #7aa2e0; background: #f5f8fd; }
.sc-alg-cmt { flex: 0 1 14ch; margin-left: auto; color: #3d4658; text-align: right; }
.sc-alg-row:not(:focus-within) .sc-alg-cmt:placeholder-shown { opacity: 0; }
.sc-alg-field::placeholder, .sc-alg-cmt::placeholder { color: #b6bdca; }
.sc-alg-lines { padding: 3px 0; }
.sc-alg-line { display: flex; line-height: 1.5; }
.sc-alg-number { flex: 0 0 2em; text-align: right; padding-right: 0.6em; font-size: 0.85em; color: #3d4658; }
.sc-alg-body { flex: 1; }
.sc-alg-comment { float: right; color: #3d4658; }
.sc-smallcaps { font-variant: small-caps; }
/* Theorems, definitions, remarks and proofs, as amsthm sets them. */
.sc-render-theorem { position: relative; }
.sc-theorem-plain .sc-theorem-text { font-style: italic; }
.sc-theorem-paragraph + .sc-theorem-paragraph { margin-top: 0.5em; }
.sc-theorem-label { position: absolute; right: 0; top: 0.2em; }
.sc-theorem-list { margin: 0.2em 0; padding-left: 1.6em; list-style: disc outside; }
ol.sc-theorem-list { list-style: decimal outside; }
.sc-theorem-list li { display: list-item; }
.sc-qed { float: right; }
.sc-qed-line { float: none; text-align: right; }
/* An equation in a statement pending deletion isn't numbered, as in the PDF. */
.ProseMirror .sc-statement.sc-block-del .sc-eqno::before { counter-increment: none; content: ""; }
.ProseMirror .sc-statement .sc-st-content > .sc-latex-render { font-style: normal; }
/* Statements (Phase 5 step 4b-1): amsthm's look; the bar above it while it holds the cursor. */
.ProseMirror .sc-statement { position: relative; margin: 0.8em 0; }
.ProseMirror .sc-statement[data-style="plain"] .sc-st-content p { font-style: italic; }
.ProseMirror .sc-st-head { font-style: normal; }
.ProseMirror i.sc-st-head { font-style: italic; }
.ProseMirror .sc-statement .sc-st-content p { margin: 0.35em 0; }
.ProseMirror .sc-statement.sc-st-active { outline: 1px solid #d3d9e4; outline-offset: 4px; border-radius: 2px; }
.sc-st-tools {
  position: absolute; right: 0; top: -30px; z-index: 3; display: none; align-items: center; gap: 6px;
  padding: 2px 4px; background: #fff; border: 1px solid #d3d9e4; border-radius: 6px; font: 11px Inter, system-ui, sans-serif;
}
.ProseMirror .sc-statement.sc-st-active .sc-st-tools, .ProseMirror .sc-statement:focus-within .sc-st-tools { display: flex; }
.sc-st-tools .sc-dropdown { height: 26px; min-width: 120px; font-size: 12px; padding: 0 4px 0 8px; }
/* The kind's list: as the app's menus (theme.css .q-menu.sc-menu). */
.sc-st-menu {
  position: fixed; z-index: 3100; min-width: 180px; padding: 6px; background: #fff;
  border: 1px solid #d3d9e4; border-radius: 10px; box-shadow: 0 12px 32px rgba(20, 30, 60, 0.16);
  font: 13px Inter, system-ui, sans-serif; color: #1d2433;
}
.sc-st-menu-item {
  display: flex; width: 100%; align-items: center; gap: 8px; padding: 7px 12px 7px 8px; border: 0; border-radius: 6px;
  background: transparent; font: inherit; color: inherit; text-align: left; cursor: pointer;
}
.sc-st-menu-item:hover, .sc-st-menu-item:focus-visible { background: #eef2fb; outline: none; }
.sc-st-menu-check { display: inline-flex; width: 14px; color: #2453c4; }
.sc-st-name { font: inherit; width: 16ch; border: 1px solid #d3d9e4; border-radius: 4px; padding: 2px 6px; outline: none; }
.sc-st-name:focus { border-color: #7aa2e0; box-shadow: 0 0 0 2px #e3ecfa; }
.ProseMirror .sc-statement.sc-block-del .sc-st-content { color: #a3281d; text-decoration: line-through; }
.sc-render-code .hljs-meta, .sc-render-code .hljs-type, .sc-render-code .hljs-attr { color: #6b5d2a; }

/* AI toolbar over the selection (mockup). */
.sc-ai-toolbar {
  position: fixed; z-index: 3000; display: none; flex-wrap: nowrap; align-items: center; gap: 2px;
  white-space: nowrap; max-width: calc(100vw - 16px); overflow-x: auto;
  background: #fff; border: 1px solid #d3d9e4; border-radius: 10px; padding: 4px;
  box-shadow: 0 10px 28px rgba(20, 30, 60, 0.18);
  font: 13px Inter, system-ui, sans-serif; color: #1d2433;
}
.sc-ai-group { font-size: 11px; color: #5b6475; padding: 0 6px; }
.sc-ai-sep { width: 1px; height: 22px; background: #d3d9e4; margin: 0 4px; }
.sc-tb {
  background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 6px 9px;
  min-height: 32px; white-space: nowrap; font: inherit; color: inherit; cursor: pointer;
}
.sc-tb:hover { background: #e6eaf2; border-color: #d3d9e4; }
.sc-tb.sc-accent { color: #2453c4; font-weight: 600; }
.sc-tb.sc-quiet { color: #5b6475; }
.sc-tb.sc-soon { color: #a7aebb; cursor: default; }
.sc-tb.sc-soon:hover { background: transparent; border-color: transparent; }
.sc-cm-sep { height: 1px; background: #e3e7ee; margin: 4px 6px; }

/* Ask's box above the selection (mockup). */
.sc-ask-box {
  position: fixed; z-index: 3050; display: none; gap: 8px; align-items: center;
  background: #fff; border: 1px solid #2453c4; border-radius: 10px; padding: 8px;
  box-shadow: 0 8px 24px rgba(36, 83, 196, 0.15); font: 13px Inter, system-ui, sans-serif;
}
.sc-ask-label { font-size: 12px; font-weight: 600; color: #2453c4; }
.sc-ask-input {
  flex: 1; min-width: 0; border: 1px solid #c9d1de; border-radius: 6px; padding: 8px;
  font: inherit; font-size: 13px; color: #1d2433; outline: none;
}
.sc-ask-input:focus { border-color: #2453c4; }
.sc-ask-box button { min-height: 32px; padding: 4px 12px; border-radius: 6px; font: inherit; cursor: pointer; }
.sc-ask-box .pri { background: #2453c4; color: #fff; border: 1px solid #2453c4; font-weight: 600; }
.sc-ask-box .pri:disabled { opacity: 0.5; cursor: default; }
.sc-ask-box .btn { background: #fff; color: #1d2433; border: 1px solid #c9d1de; }

/* Links (Phase 5 step 8): the text, the box to insert or edit one, the bar under it. */
.ProseMirror a.sc-link { color: #2453c4; text-decoration: underline; text-underline-offset: 2px; cursor: text; }
.sc-link-box {
  position: fixed; z-index: 3000; width: 360px; display: flex; flex-direction: column; gap: 8px;
  background: #fff; border: 1px solid #d3d9e4; border-radius: 10px; padding: 10px 12px;
  box-shadow: 0 10px 28px rgba(20, 30, 60, 0.18); font: 13px Inter, system-ui, sans-serif; color: #1d2433;
}
.sc-link-row { display: flex; align-items: center; gap: 8px; }
.sc-link-row span { width: 56px; font-size: 12px; color: #5b6475; }
.sc-link-row input {
  flex: 1; min-width: 0; border: 1px solid #c9d1de; border-radius: 6px; padding: 6px 8px;
  font: inherit; color: #1d2433; outline: none;
}
.sc-link-row input:focus { border-color: #2453c4; }
.sc-link-row input:disabled { background: #f4f6fa; }
.sc-link-buttons { display: flex; justify-content: flex-end; gap: 6px; }
.sc-link-buttons button { min-height: 30px; padding: 4px 12px; border-radius: 6px; font: inherit; cursor: pointer; }
.sc-link-buttons .pri { background: #2453c4; color: #fff; border: 1px solid #2453c4; font-weight: 600; }
.sc-link-buttons .pri:disabled { opacity: 0.5; cursor: default; }
.sc-link-buttons .btn { background: #fff; color: #1d2433; border: 1px solid #c9d1de; }
.sc-link-bar {
  position: fixed; z-index: 2900; display: none; align-items: center; gap: 2px; max-width: 460px;
  background: #fff; border: 1px solid #d3d9e4; border-radius: 8px; padding: 3px 4px 3px 10px;
  box-shadow: 0 6px 18px rgba(20, 30, 60, 0.16); font: 12px Inter, system-ui, sans-serif; color: #1d2433;
}
.sc-link-address { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #2453c4; margin-right: 6px; }
.sc-link-action { background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 3px 8px; font: inherit; color: inherit; cursor: pointer; }
.sc-link-action:hover { background: #eef2fa; }

/* PDF preview pages. */
.sc-pdf-pages { display: flex; flex-direction: column; align-items: center; gap: 14px; padding: 16px 0; }
.sc-pdf-pages canvas { display: block; box-shadow: 0 2px 8px rgba(20, 30, 60, 0.14); background: #fff; }
.sc-pdf-page { position: relative; }
.sc-pdf-zoom {
  flex: none; display: flex; align-items: center; justify-content: center; gap: 2px;
  height: 30px; border-top: 1px solid #dfe2e8; background: #f7f8fa;
  font: 12px Inter, system-ui, sans-serif; user-select: none;
}
.sc-pdf-zoom button {
  border: 1px solid transparent; background: none; border-radius: 4px; padding: 2px 8px;
  color: #3d4657; cursor: pointer; font: inherit; line-height: 18px;
}
.sc-pdf-zoom button:hover { background: #e8ecf2; }
.sc-pdf-zoom button.on { border-color: #c4d1f0; background: #eef2fb; color: #2453c4; }
.sc-pdf-zoom .sc-zoom-percent { min-width: 48px; font-variant-numeric: tabular-nums; }
.sc-zoom-line { width: 1px; height: 16px; background: #d5dbe5; margin: 0 6px; }
.sc-pdf-flash { position: absolute; pointer-events: none; border-radius: 3px; background: rgba(255, 213, 79, 0.55); outline: 2px solid rgba(224, 177, 0, 0.9); animation: sc-pdf-flash 1.6s ease-out forwards; }
@keyframes sc-pdf-flash { 0%, 60% { opacity: 1; } 100% { opacity: 0; } }
/* Page limits (Phase 7 step 7f): the last allowed page yellow, pages over it red. */
.sc-pdf-page.sc-pdf-last canvas { outline: 3px solid #e0b100; outline-offset: 0; }
.sc-pdf-page.sc-pdf-over canvas { outline: 3px solid #d13438; outline-offset: 0; }
.sc-pdf-limit { position: absolute; top: -12px; right: 0; font: 600 11px/1.4 system-ui, sans-serif;
  padding: 0 6px; border-radius: 3px; color: #fff; pointer-events: none; }
.sc-pdf-last .sc-pdf-limit { background: #e0b100; color: #3b2f00; }
.sc-pdf-over .sc-pdf-limit { background: #d13438; }
.sc-pdf-ins { position: absolute; background: rgba(46, 160, 90, 0.22); border-bottom: 1px solid rgba(46, 125, 79, 0.7); cursor: pointer; }
.sc-pdf-ins:hover { background: rgba(46, 160, 90, 0.36); }
.sc-pdf-del { position: absolute; width: 3px; background: #a3281d; border-radius: 1px; cursor: pointer; }
.sc-pdf-del::before { content: ""; position: absolute; left: -4px; right: -4px; top: -2px; bottom: -2px; }
.sc-pdf-bar { position: absolute; width: 2px; background: #2e7d4f; pointer-events: none; }

/* A figure or table pending as a whole (step 3d): framed green when new; struck,
   faded and not numbered when deleted (as in the PDF, where it is gone). */
.ProseMirror .sc-block-ins { outline: 2px solid #2e7d4f; outline-offset: 6px; border-radius: 2px; background: #f3faf5; }
.ProseMirror .sc-block-del { outline: 2px dashed #a3281d; outline-offset: 6px; border-radius: 2px; counter-increment: none; }
.ProseMirror .sc-block-del img, .ProseMirror .sc-block-del table { opacity: 0.4; }
.ProseMirror .sc-block-del .sc-fig-caption, .ProseMirror .sc-block-del .sc-table-caption,
.ProseMirror .sc-block-del td, .ProseMirror .sc-block-del th { color: #a3281d; text-decoration: line-through; text-decoration-color: #a3281d; }
.ProseMirror .sc-block-del .sc-fig-caption::before, .ProseMirror .sc-block-del .sc-table-caption::before { content: none; }
.ProseMirror .sc-block-del .sc-change-buttons, .ProseMirror .sc-block-ins .sc-change-buttons { text-decoration: none; font-variant: normal; }
`;

let injected = false;

export function injectStyles() {
  if (injected) return;
  injected = true;
  const style = document.createElement("style");
  style.dataset.sciribe = "components";
  style.textContent = CSS;
  document.head.appendChild(style);
  // The hints CSS draws in empty boxes, from the text file (quoted for content:).
  const hints = {
    "table-caption": "editor.styles.table_caption",
    caption: "editor.styles.caption",
    equation: "editor.styles.equation",
  };
  for (const [name, key] of Object.entries(hints)) {
    document.documentElement.style.setProperty(`--sc-hint-${name}`, JSON.stringify(tx(key)));
  }
}
