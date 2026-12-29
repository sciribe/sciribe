// Algorithms (pseudocode) in the Word view (Phase 5 step 4c-1). An algorithm stays what
// it is: a LaTeX block, an `algorithm` float with its \caption, \label and steps (so
// the LaTeX view, the file and the AI see the same LaTeX). Here it is inserted,
// numbered (Algorithm 1) and edited: a click opens a box under it with its caption, a
// Line numbers switch, step buttons and the steps as LaTeX, drawn live above.
// The package is algpseudocode; a paper whose algorithms are written for algorithm2e or
// the older algorithmic keeps that, and the step buttons write in its style.

import { NodeSelection, TextSelection } from "@tiptap/pm/state";
import { blockPlace, selectOnFocus } from "./figure.js";
import { showToast } from "./fields.js";
import { hideKeyboard, setEquationSource } from "./equations.js";
import { NO_TRACK, newId } from "./track_edits.js";
import { algorithmKey, renameAlgorithmKey } from "./xref.js";
import { stepField } from "./step_field.js";
import { depths, indentRow, lineOfRow, newRow, outdentRow, parseSteps, removeRow, rowOfLine, rowSpec, writeSteps } from "./algorithm_steps.js";

import { tx } from "./text.js";
// The box's mode (step 4c-3a): the steps as rows (Visual) or as LaTeX, remembered.
const MODE_KEY = "sciribe.algorithmMode";
const savedMode = () => {
  try {
    return localStorage.getItem(MODE_KEY) === "latex" ? "latex" : "visual";
  } catch {
    return "visual";
  }
};
const PLACEHOLDERS = { State: "step", Statex: "text", Return: "value", Require: "inputs", Ensure: "outputs" };

const ALGORITHM = /^\s*\\begin\{(algorithm\*?|algorithm2e)\}/;
export const isAlgorithm = (source) => ALGORITHM.test(source || "");

const ALGORITHM2E = /\\(KwIn|KwOut|KwData|KwResult|KwRet|SetAlgo\w*|eIf|uIf|ForEach|DontPrintSemicolon)\b|\\;/;
const OLD = /\\(STATE|IF|ENDIF|FOR|ENDFOR|WHILE|ENDWHILE|REQUIRE|ENSURE|RETURN)\b/;

/** The style the paper's algorithms are written in, as the preamble reads it
 *  (writer.algorithm_style): "algorithm2e", "algorithmic" or "algpseudocode". */
export function algorithmStyle(text) {
  // Only inside algorithms: \; is a space in maths too.
  const inside = (text.match(/\\begin\{(algorithm\*?|algorithm2e|algorithmic)\}[\s\S]*?\\end\{\1\}/g) || []).join("\n");
  if (ALGORITHM2E.test(inside)) return "algorithm2e";
  if (OLD.test(inside)) return "algorithmic";
  return "algpseudocode";
}

/** A new algorithm in the style: a caption to write and a starting set of steps. */
export function newAlgorithm(style) {
  if (style === "algorithm2e") return "\\begin{algorithm}\n\\caption{}\n\\KwIn{}\n\\KwOut{}\n\\;\n\\end{algorithm}";
  if (style === "algorithmic") return "\\begin{algorithm}\n\\caption{}\n\\begin{algorithmic}[1]\n\\REQUIRE\n\\ENSURE\n\\STATE\n\\end{algorithmic}\n\\end{algorithm}";
  return "\\begin{algorithm}\n\\caption{}\n\\begin{algorithmic}[1]\n\\Require\n\\Ensure\n\\State\n\\end{algorithmic}\n\\end{algorithm}";
}

// What each step button puts in, by style: its lines (two spaces a level deeper), the
// cursor at "|" (inside the first braces).
const STEPS = {
  algpseudocode: {
    Step: ["\\State |"],
    If: ["\\If{|}", "  \\State", "\\EndIf"],
    Else: ["\\Else", "  \\State |"],
    For: ["\\For{|}", "  \\State", "\\EndFor"],
    While: ["\\While{|}", "  \\State", "\\EndWhile"],
    Return: ["\\State \\Return |"],
    Comment: [" \\Comment{|}"],
  },
  algorithmic: {
    Step: ["\\STATE |"],
    If: ["\\IF{|}", "  \\STATE", "\\ENDIF"],
    Else: ["\\ELSE", "  \\STATE |"],
    For: ["\\FOR{|}", "  \\STATE", "\\ENDFOR"],
    While: ["\\WHILE{|}", "  \\STATE", "\\ENDWHILE"],
    Return: ["\\RETURN |"],
    Comment: [" \\COMMENT{|}"],
  },
  algorithm2e: {
    Step: ["|\\;"],
    If: ["\\eIf{|}{", "  \\;", "}{", "  \\;", "}"],
    Else: null, // an If has its else part (\eIf)
    For: ["\\For{|}{", "  \\;", "}"],
    While: ["\\While{|}{", "  \\;", "}"],
    Return: ["\\KwRet{|}\\;"],
    Comment: [" \\tcp*{|}"],
  },
};
const STEP_TIPS = {
  Step: "A step",
  If: tx("editor.algorithms.if_then_with_its_end"),
  Else: tx("editor.algorithms.else_inside_an_if"),
  For: tx("editor.algorithms.a_for_loop_with_its"),
  While: tx("editor.algorithms.a_while_loop_with_its"),
  Return: tx("editor.algorithms.return_a_value"),
  Comment: tx("editor.algorithms.a_comment_at_the_end"),
};

/** The text with a step put in at the cursor (`from`–`to`): on the cursor's line when
 *  it is empty, else on a new line after it, at its indent; a comment goes at the end
 *  of the line. Returns { text, caret }. */
export function withStep(text, from, to, lines, name = "") {
  const lineStart = text.lastIndexOf("\n", from - 1) + 1;
  let lineEnd = text.indexOf("\n", to);
  if (lineEnd < 0) lineEnd = text.length;
  const line = text.slice(lineStart, lineEnd);
  let indent = /^[ \t]*/.exec(line)[0];
  if (name === "Else") {
    // On an If's line: before its end; in its body: a level out, after the line.
    if (/^\s*\\(If|IF|ElsIf|ELSIF)\b/.test(line)) {
      let depth = 0;
      let at = lineEnd;
      while (at < text.length) {
        const next = text.indexOf("\n", at + 1);
        const end = next < 0 ? text.length : next;
        const l = text.slice(at + 1, end);
        if (/^\s*\\(If|IF)\b/.test(l)) depth++;
        else if (/^\s*\\(EndIf|ENDIF)\b/.test(l)) {
          if (depth === 0) {
            const block = lines.map((x) => indent + x).join("\n");
            const caretIn = block.indexOf("|");
            const out = `${text.slice(0, at)}\n${block.replace("|", "")}${text.slice(at)}`;
            return { text: out, caret: at + 1 + caretIn };
          }
          depth--;
        }
        at = end;
      }
    } else {
      indent = indent.slice(0, Math.max(0, indent.length - 2));
    }
  }
  if (lines.length === 1 && lines[0].startsWith(" ")) {
    // A comment: at the end of the line.
    const body = line.replace(/\s+$/, "");
    const piece = lines[0];
    const out = text.slice(0, lineStart) + body + piece.replace("|", "") + text.slice(lineEnd);
    return { text: out, caret: lineStart + body.length + piece.indexOf("|") };
  }
  const block = lines.map((l) => indent + l).join("\n");
  const caretIn = block.indexOf("|");
  const clean = block.replace("|", "");
  if (!line.trim()) {
    const out = text.slice(0, lineStart) + clean + text.slice(lineEnd);
    return { text: out, caret: lineStart + caretIn };
  }
  const out = `${text.slice(0, lineEnd)}\n${clean}${text.slice(lineEnd)}`;
  return { text: out, caret: lineEnd + 1 + caretIn };
}

// The parts of an algorithm's source: its caption (and where), the steps (and where),
// whether its lines are numbered.
function readGroup(text, open) {
  let depth = 0;
  for (let i = open; i < text.length; i++) {
    if (text[i] === "\\") i++;
    else if (text[i] === "{") depth++;
    else if (text[i] === "}" && --depth === 0) return i;
  }
  return -1;
}

export function algorithmParts(source) {
  const caption = /\\caption\s*\{/.exec(source);
  let captionText = "";
  let captionFrom = -1;
  let captionTo = -1;
  if (caption) {
    captionFrom = caption.index + caption[0].length;
    captionTo = readGroup(source, captionFrom - 1);
    if (captionTo >= 0) captionText = source.slice(captionFrom, captionTo);
  }
  const inner = /\\begin\{algorithmic\}(\[[^\]]*\])?\n?/.exec(source);
  if (inner) {
    const stepsFrom = inner.index + inner[0].length;
    const close = source.indexOf("\\end{algorithmic}", stepsFrom);
    const option = inner[1] ? inner[1].slice(1, -1).trim() : "";
    return {
      caption: captionText,
      captionFrom,
      captionTo,
      stepsFrom,
      stepsTo: close < 0 ? source.length : close,
      numbered: option !== "" && Number(option) > 0,
    };
  }
  // algorithm2e: the steps are what follows the caption and labels.
  const env = /^\s*\\begin\{(algorithm\*?|algorithm2e)\}(\[[^\]]*\])?\n?/.exec(source);
  const end = source.lastIndexOf(`\\end{${env?.[1] ?? "algorithm"}}`);
  // Past what leads it: the caption, labels and the package's settings.
  let stepsFrom = env ? env[0].length : 0;
  for (;;) {
    const rest = source.slice(stepsFrom);
    const ws = /^\s*/.exec(rest)[0].length;
    if (caption && caption.index === stepsFrom + ws && captionTo >= 0) {
      stepsFrom = captionTo + 1;
      continue;
    }
    const lead = /^\\(label\{[^}]*\}|LinesNumbered\b|DontPrintSemicolon\b|SetAlgo\w*(\{[^}]*\})?)/.exec(rest.slice(ws));
    if (!lead) break;
    stepsFrom += ws + lead[0].length;
  }
  if (source[stepsFrom] === "\n") stepsFrom += 1;
  return {
    caption: captionText,
    captionFrom,
    captionTo,
    stepsFrom,
    stepsTo: end < 0 ? source.length : end,
    numbered: /\\LinesNumbered\b/.test(source),
  };
}

export function stepsOf(source) {
  const p = algorithmParts(source);
  return source.slice(p.stepsFrom, p.stepsTo).replace(/\s+$/, "");
}

export function withSteps(source, steps) {
  const p = algorithmParts(source);
  const body = steps.replace(/\s+$/, "");
  return `${source.slice(0, p.stepsFrom)}${body}${body ? "\n" : ""}${source.slice(p.stepsTo)}`;
}

export function withCaption(source, caption) {
  const p = algorithmParts(source);
  const text = caption.replace(/\n/g, " ");
  if (p.captionFrom >= 0 && p.captionTo >= 0) return source.slice(0, p.captionFrom) + text + source.slice(p.captionTo);
  const env = /^\s*\\begin\{(algorithm\*?|algorithm2e)\}(\[[^\]]*\])?/.exec(source);
  const at = env ? env[0].length : 0;
  return `${source.slice(0, at)}\n\\caption{${text}}${source.slice(at)}`;
}

export function withLineNumbers(source, on) {
  if (/\\begin\{algorithmic\}/.test(source)) {
    return source.replace(/\\begin\{algorithmic\}(\[[^\]]*\])?/, on ? "\\begin{algorithmic}[1]" : "\\begin{algorithmic}");
  }
  if (on) return /\\LinesNumbered\b/.test(source) ? source : source.replace(/^(\s*\\begin\{(algorithm\*?|algorithm2e)\}(\[[^\]]*\])?)/, "$1\n\\LinesNumbered");
  return source.replace(/\n?[ \t]*\\LinesNumbered\b/, "");
}

function tracker(editor) {
  const t = editor.storage.trackEdits;
  return t?.on && t.author ? t.author : null;
}

/** The style for a new algorithm in the Word view: that of the paper's algorithms. */
function paperStyle(doc) {
  let text = "";
  doc.descendants((node) => {
    if (node.type.name === "latexBlock" && isAlgorithm(node.attrs.source)) text += node.attrs.source;
    return node.type.name !== "latexBlock";
  });
  return algorithmStyle(text);
}

/** Insert → Algorithm (pseudocode), Word view: an algorithm at the cursor (in place of
 *  an empty paragraph, else after the cursor's block; a float, so not inside a
 *  theorem), its box open at the caption. With Track changes on it is new as a whole. */
export function insertAlgorithm(editor) {
  const { state } = editor;
  const { $from, empty } = state.selection;
  const source = newAlgorithm(paperStyle(state.doc));
  const author = tracker(editor);
  const changes = author ? [{ kind: "insertion", id: newId(), author, from: 0, to: source.length }] : [];
  const node = state.schema.nodes.latexBlock.create({ source, changes });
  const top = $from.depth >= 1 ? $from.node(1) : null;
  const tr = state.tr;
  let at;
  if (empty && top?.type.name === "paragraph" && !top.content.size && $from.depth === 1) {
    at = $from.before(1);
    tr.replaceWith(at, at + top.nodeSize, node);
  } else {
    at = blockPlace(state.doc, $from.pos);
    tr.insert(at, node);
  }
  if (at + node.nodeSize >= tr.doc.content.size) tr.insert(at + node.nodeSize, state.schema.nodes.paragraph.create());
  tr.setSelection(NodeSelection.create(tr.doc, at)).setMeta(NO_TRACK, true).scrollIntoView();
  editor.view.dispatch(tr);
  focusAlgorithmBox(editor, at, "caption");
}

/** The box of the algorithm at `pos`, focused: its caption or its steps. */
export function focusAlgorithmBox(editor, pos, part = "steps") {
  // Again while the menu that asked for it fades out (it holds the focus till then).
  let tries = 0;
  const go = () => {
    const dom = editor.view.nodeDOM(pos);
    const box = dom?.querySelector?.(".sc-alg-box");
    const el = part === "caption" ? box?.querySelector(".sc-alg-caption-input") : box?.sciribeStepsField?.();
    if (el && document.activeElement !== el && !el.contains(document.activeElement)) {
      const active = document.activeElement;
      if (tries === 0 || !active || active === document.body || active.closest(".q-menu")) {
        if (el.sciribeFocusEnd) el.sciribeFocusEnd();
        else {
          el.focus();
          el.setSelectionRange(el.value.length, el.value.length);
        }
      }
    }
    if (++tries < 12) setTimeout(go, 60);
  };
  setTimeout(go, 0);
}

// The box under an algorithm. `getPos` and `editor` as the node view has them;
// returns { dom, show(node), open, close }.
export function algorithmBox(editor, getPos) {
  const box = document.createElement("div");
  box.className = "sc-eq-box sc-alg-box";
  box.contentEditable = "false";
  const head = document.createElement("div");
  head.className = "sc-eq-head";
  const title = document.createElement("span");
  title.className = "sc-eq-title";
  title.textContent = "Algorithm";
  const caption = document.createElement("input");
  caption.className = "sc-alg-caption-input";
  caption.spellcheck = true;
  caption.placeholder = tx("editor.algorithms.caption");
  caption.title = tx("editor.algorithms.its_caption_algorithm_1_caption");
  caption.setAttribute("aria-label", tx("editor.algorithms.algorithm_caption"));
  const numbered = document.createElement("button");
  numbered.type = "button";
  numbered.className = "sc-eq-number";
  // The key cross-references use (step 4c-2), as an equation's: renaming it renames them.
  const keyBox = document.createElement("input");
  keyBox.className = "sc-fig-key sc-eq-key";
  keyBox.spellcheck = false;
  keyBox.placeholder = "key";
  keyBox.title = tx("editor.algorithms.key_for_cross_references_renaming");
  keyBox.setAttribute("aria-label", tx("editor.algorithms.algorithm_key"));
  const hint = document.createElement("span");
  hint.className = "sc-eq-hint";
  const hints = () => {
    const inRows = rowsEl.contains(document.activeElement);
    hint.textContent = !box.contains(document.activeElement)
      ? tx("editor.algorithms.enter_to_edit")
      : inRows
        ? tx("editor.algorithms.enter_adds_a_step_tab")
        : tx("editor.algorithms.tab_indents_esc_to_close");
  };
  // Visual (a row per step) or LaTeX (step 4c-3a), as the equation box's switch.
  const modes = document.createElement("span");
  modes.className = "sc-eq-modes";
  modes.setAttribute("role", "group");
  modes.setAttribute("aria-label", tx("editor.algorithms.edit_as"));
  const modeButton = (name, label, tip) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "sc-eq-mode";
    b.dataset.mode = name;
    b.textContent = label;
    b.title = tip;
    b.addEventListener("mousedown", (event) => event.preventDefault());
    b.addEventListener("click", () => setMode(name, true));
    modes.append(b);
    return b;
  };
  const visualButton = modeButton("visual", tx("editor.algorithms.visual"), tx("editor.algorithms.edit_the_steps_as_you"));
  const latexButton = modeButton("latex", "LaTeX", tx("editor.algorithms.edit_the_steps_latex"));
  const rowsEl = document.createElement("div");
  rowsEl.className = "sc-alg-rows";
  hints();
  head.append(title, modes, caption, numbered, keyBox, hint);
  const buttons = document.createElement("div");
  buttons.className = "sc-alg-buttons";
  buttons.setAttribute("role", "toolbar");
  buttons.setAttribute("aria-label", tx("editor.algorithms.steps"));
  const steps = document.createElement("textarea");
  steps.className = "sc-eq-input sc-alg-steps";
  steps.spellcheck = false;
  steps.rows = 4;
  steps.setAttribute("aria-label", tx("editor.algorithms.the_algorithm_s_steps_in"));
  const error = document.createElement("div");
  error.className = "sc-eq-error";
  box.append(head, buttons, rowsEl, steps, error);

  let current = null;
  const pos = () => {
    const p = getPos();
    return typeof p === "number" ? p : null;
  };
  const style = () => algorithmStyle(current?.attrs.source || "");
  const fit = () => {
    steps.rows = Math.max(4, Math.min(16, steps.value.split("\n").length + 1));
  };
  const write = (next) => {
    const at = pos();
    if (at !== null && current) setEquationSource(editor, at, next);
  };

  for (const name of Object.keys(STEP_TIPS)) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "sc-alg-step";
    b.dataset.step = name;
    b.textContent = name;
    b.title = STEP_TIPS[name];
    b.addEventListener("mousedown", (event) => event.preventDefault());
    b.addEventListener("click", () => {
      const lines = STEPS[style()][name];
      if (!lines || !current) return;
      if (visual()) return stepInRows(lines, name);
      const focused = document.activeElement === steps;
      const from = focused ? steps.selectionStart : steps.value.length;
      const to = focused ? steps.selectionEnd : steps.value.length;
      const { text, caret } = withStep(steps.value, from, to, lines, name);
      steps.value = text;
      steps.focus();
      steps.setSelectionRange(caret, caret);
      fit();
      write(withSteps(current.attrs.source, text));
    });
    buttons.append(b);
  }

  steps.addEventListener("input", () => {
    if (!current) return;
    fit();
    write(withSteps(current.attrs.source, steps.value));
  });
  steps.addEventListener("keydown", (event) => {
    event.stopPropagation(); // the editor's shortcuts stay out of the box
    if (event.key === "Escape") {
      event.preventDefault();
      close(true);
    } else if (event.key === "Tab") {
      // Tab indents the cursor's lines two spaces, Shift+Tab takes two away.
      event.preventDefault();
      const { value, selectionStart: a, selectionEnd: b } = steps;
      const start = value.lastIndexOf("\n", a - 1) + 1;
      const end = value.indexOf("\n", b) < 0 ? value.length : value.indexOf("\n", b);
      const lines = value.slice(start, end).split("\n");
      const changed = lines.map((l) => (event.shiftKey ? l.replace(/^ {1,2}|^\t/, "") : `  ${l}`));
      steps.value = value.slice(0, start) + changed.join("\n") + value.slice(end);
      const shift = changed[0].length - lines[0].length;
      const total = changed.join("\n").length - lines.join("\n").length;
      steps.setSelectionRange(Math.max(start, a + shift), b + total);
      write(withSteps(current.attrs.source, steps.value));
    }
  });
  caption.addEventListener("input", () => current && write(withCaption(current.attrs.source, caption.value)));
  caption.addEventListener("keydown", (event) => {
    event.stopPropagation();
    if (event.key === "Enter") {
      event.preventDefault();
      box.sciribeStepsField().focus();
    } else if (event.key === "Escape") {
      event.preventDefault();
      close(true);
    }
  });
  numbered.addEventListener("mousedown", (event) => event.preventDefault());
  numbered.addEventListener("click", () => {
    if (!current) return;
    write(withLineNumbers(current.attrs.source, !algorithmParts(current.attrs.source).numbered));
  });
  const leave = () => {
    hints();
    setTimeout(() => {
      if (box.contains(document.activeElement)) return;
      const sel = editor.state.selection;
      if (!(sel instanceof NodeSelection && sel.from === pos())) close(false);
    }, 0);
  };
  for (const el of [steps, caption]) {
    el.addEventListener("focus", hints);
    el.addEventListener("blur", leave);
  }
  selectOnFocus(keyBox);
  const commitKey = () => {
    const at = pos();
    if (at === null || !current) return;
    const why = renameAlgorithmKey(editor, at, keyBox.value);
    if (why) {
      showToast(why);
      keyBox.value = algorithmKey(current.attrs.source);
    }
  };
  keyBox.addEventListener("keydown", (event) => {
    event.stopPropagation();
    if (event.key === "Enter") {
      event.preventDefault();
      commitKey();
      box.sciribeStepsField().focus();
    } else if (event.key === "Escape") {
      event.preventDefault();
      keyBox.value = algorithmKey(current?.attrs.source || "");
      box.sciribeStepsField().focus();
    }
  });
  keyBox.addEventListener("focus", hints);
  keyBox.addEventListener("blur", () => {
    if (current && keyBox.value.trim() !== algorithmKey(current.attrs.source)) commitKey();
    leave();
  });

  // The rows (step 4c-3a): the parsed steps, the one with the cursor.
  let mode = savedMode();
  let parsed = null; // { rows, old, tail } or { why }
  let at = -1; // the row with the cursor
  const visual = () => mode === "visual" && parsed && !parsed.why;
  const rowsText = () => writeSteps(parsed.rows, parsed.old, parsed.tail);
  const commitRows = () => current && write(withSteps(current.attrs.source, rowsText()));
  let mains = []; // each row's text or condition field (step 4c-3b), or null
  const fields = (i) => {
    const row = rowsEl.children[i];
    return row ? [mains[i] || null, row.querySelector(".sc-alg-cmt")] : [null, null];
  };
  const focusRow = (i, part = "main", caret = "end") => {
    const [main, cmt] = fields(Math.max(0, Math.min(i, parsed.rows.length - 1)));
    if (main && part !== "comment") return main.focusAt(caret);
    if (!cmt) return;
    cmt.focus();
    const p = caret === "start" ? 0 : cmt.value.length;
    cmt.setSelectionRange(p, p);
  };
  const renderRows = () => {
    const ds = depths(parsed.rows);
    const numbers = algorithmParts(current?.attrs.source || "").numbered;
    let n = 0;
    mains = [];
    rowsEl.replaceChildren(
      ...parsed.rows.map((row, i) => {
        const spec = rowSpec(row);
        const el = document.createElement("div");
        el.className = `sc-alg-row sc-alg-r-${spec.role || "step"}`;
        const no = document.createElement("span");
        no.className = "sc-alg-no";
        if (numbers && spec.numbered) no.textContent = `${++n}:`;
        // The indent after the number, as the PDF has it.
        const indent = document.createElement("span");
        indent.className = "sc-alg-indent";
        indent.style.width = `${ds[i] * 1.4}em`;
        el.append(no, indent);
        const word = (w) => w && el.append(Object.assign(document.createElement("b"), { className: "sc-alg-kw", textContent: w }));
        word(spec.before);
        if (spec.cond || spec.text) {
          // Text with maths typed visually: $ opens a maths field (step 4c-3b).
          const field = stepField({
            value: spec.cond ? row.cond : row.text,
            placeholder: spec.cond ? "condition" : PLACEHOLDERS[row.kind] || "",
            label: spec.cond ? `${spec.before} condition` : tx("editor.algorithms.step"),
            spellcheck: !spec.cond,
            onInput: (value) => {
              parsed.rows[i] = { ...parsed.rows[i], [spec.cond ? "cond" : "text"]: value, dirty: true };
              commitRows();
            },
            onKey: (event, where) => rowKey(event, i, "main", where),
          });
          if (spec.cond) field.el.classList.add("sc-alg-cond");
          field.el.sciribeFocusEnd = () => field.focusAt("end");
          mains[i] = field;
          wire(field.el, i);
          el.append(field.el);
        }
        word(spec.after);
        const cmt = document.createElement("input");
        cmt.className = "sc-alg-cmt";
        cmt.value = row.comment;
        cmt.placeholder = "▷ comment";
        cmt.setAttribute("aria-label", tx("editor.algorithms.comment"));
        cmt.addEventListener("input", () => {
          parsed.rows[i] = { ...parsed.rows[i], comment: cmt.value, dirty: true };
          commitRows();
        });
        cmt.addEventListener("keydown", (event) =>
          rowKey(event, i, "comment", {
            empty: !cmt.value,
            atStart: cmt.selectionStart === 0 && cmt.selectionEnd === 0,
            atEnd: cmt.selectionStart === cmt.value.length,
          }),
        );
        wire(cmt, i);
        el.append(cmt);
        return el;
      }),
    );
  };
  function wire(el, i) {
    // focusin and focusout: a maths field inside counts as the row's.
    el.addEventListener("focusin", () => {
      at = i;
      hints();
    });
    el.addEventListener("focusout", leave);
  }
  // A change to the rows' structure: written, drawn again, the cursor put back.
  const restructure = (rows, index, part = "main", caret = "end") => {
    parsed = { ...parsed, rows };
    commitRows();
    renderRows();
    focusRow(index, part, caret);
  };
  function rowKey(event, i, part, { empty, atStart, atEnd }) {
    event.stopPropagation(); // the editor's shortcuts stay out of the box
    const rows = parsed.rows;
    if (event.key === "Escape") {
      event.preventDefault();
      close(true);
    } else if (event.key === "Enter") {
      // A new step after this one: in a block's body after its opening line.
      event.preventDefault();
      const next = [...rows.slice(0, i + 1), newRow(), ...rows.slice(i + 1)];
      restructure(next, i + 1);
    } else if (event.key === "Backspace" && atStart) {
      const [main] = fields(i);
      if (part === "comment" && main && empty) {
        event.preventDefault();
        focusRow(i, "main");
      } else if (empty && (part === "main" || !main)) {
        const next = removeRow(rows, i);
        if (!next) return;
        event.preventDefault();
        if (!next.length) next.push(newRow());
        restructure(next, Math.max(0, i - 1));
      }
    } else if (event.key === "ArrowUp" || event.key === "ArrowDown") {
      event.preventDefault();
      const k = i + (event.key === "ArrowUp" ? -1 : 1);
      if (k >= 0 && k < rows.length) focusRow(k, part);
    } else if (event.key === "ArrowRight" && part === "main" && atEnd) {
      event.preventDefault();
      focusRow(i, "comment", "start");
    } else if (event.key === "ArrowLeft" && part === "comment" && atStart && fields(i)[0]) {
      event.preventDefault();
      focusRow(i, "main");
    } else if (event.key === "Tab") {
      event.preventDefault();
      const moved = event.shiftKey ? outdentRow(rows, i) : indentRow(rows, i);
      if (moved) restructure(moved.rows, moved.index, part);
    }
  }
  // A step button in the rows: put in as in the LaTeX, at the row with the cursor.
  function stepInRows(lines, name) {
    const text = rowsText();
    const i = at >= 0 && at < parsed.rows.length ? at : parsed.rows.length - 1;
    const lineNo = i >= 0 ? lineOfRow(parsed.rows, i) : 0;
    const starts = text.split("\n").reduce((acc, l) => [...acc, acc.at(-1) + l.length + 1], [0]);
    const from = starts[Math.min(lineNo, starts.length - 1)];
    const lineEnd = starts[lineNo + 1] !== undefined ? starts[lineNo + 1] - 1 : text.length;
    const result = withStep(text, name === "Comment" ? lineEnd : from, name === "Comment" ? lineEnd : from, lines, name);
    const next = parseSteps(result.text);
    if (next.why) return;
    parsed = next;
    write(withSteps(current.attrs.source, result.text));
    renderRows();
    const caretLine = result.text.slice(0, result.caret).split("\n").length - 1;
    focusRow(rowOfLine(parsed.rows, caretLine), name === "Comment" ? "comment" : "main");
  }
  // The steps' field to focus: the last row's in Visual, else the LaTeX.
  box.sciribeStepsField = () => {
    if (!visual()) return steps;
    const all = rowsEl.querySelectorAll(".sc-alg-field, .sc-alg-cmt");
    const last = rowsEl.lastElementChild;
    return last?.querySelector(".sc-alg-field") || last?.querySelector(".sc-alg-cmt") || all[all.length - 1] || steps;
  };
  function setMode(next, focus) {
    mode = next;
    try {
      localStorage.setItem(MODE_KEY, next);
    } catch {
      // not remembered
    }
    if (current) show(current, true);
    if (focus) box.sciribeStepsField().focus();
  }
  const syncMode = () => {
    const why = style() === "algorithm2e" ? tx("editor.algorithms.written_for_algorithm2e") : parsed?.why;
    visualButton.disabled = Boolean(why);
    visualButton.title = why ? tx("editor.algorithms.its_steps_open_in_latex", { why }) : tx("editor.algorithms.edit_the_steps_as_you");
    const asVisual = visual();
    visualButton.classList.toggle("on", asVisual);
    latexButton.classList.toggle("on", !asVisual);
    visualButton.setAttribute("aria-pressed", String(asVisual));
    latexButton.setAttribute("aria-pressed", String(!asVisual));
    rowsEl.hidden = !asVisual;
    steps.hidden = asVisual;
  };

  function show(node, redraw = false) {
    current = node;
    const source = node.attrs.source;
    const parts = algorithmParts(source);
    numbered.classList.toggle("on", parts.numbered);
    numbered.setAttribute("aria-pressed", String(parts.numbered));
    numbered.textContent = parts.numbered ? tx("editor.algorithms.line_numbers") : tx("editor.algorithms.no_line_numbers");
    numbered.title = parts.numbered ? tx("editor.algorithms.click_to_leave_the_lines") : tx("editor.algorithms.click_to_number_the_lines");
    for (const b of buttons.children) b.disabled = !STEPS[style()][b.dataset.step];
    if (document.activeElement !== steps) {
      steps.value = stepsOf(source);
      fit();
    }
    // The rows: drawn again unless they are what is being typed.
    const text = stepsOf(source);
    const typing = rowsEl.contains(document.activeElement) && parsed && !parsed.why && rowsText() === text;
    if (!typing || redraw) {
      const had = rowsEl.contains(document.activeElement) ? at : -1;
      parsed = style() === "algorithm2e" ? { why: tx("editor.algorithms.written_for_algorithm2e") } : parseSteps(text);
      if (!parsed.why && !parsed.rows.length) parsed.rows.push(newRow());
      if (!parsed.why) renderRows();
      syncMode();
      if (had >= 0 && visual()) focusRow(had);
    } else syncMode();
    if (document.activeElement !== caption) caption.value = parts.caption;
    if (document.activeElement !== keyBox) keyBox.value = algorithmKey(source);
    error.textContent = parts.captionTo < 0 && parts.captionFrom >= 0 ? tx("editor.algorithms.its_caption_isn_t_closed") : "";
  }
  function open() {
    box.classList.add("open");
    hints();
  }
  function close(toEditor) {
    box.classList.remove("open");
    hideKeyboard();
    if (!toEditor) return;
    const at = pos();
    if (at === null) return;
    const { doc } = editor.state;
    const after = Math.min(at + doc.nodeAt(at).nodeSize, doc.content.size);
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.near(doc.resolve(after))));
    editor.view.focus();
  }
  return { dom: box, show, open, close };
}
