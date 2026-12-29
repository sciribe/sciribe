// A step's field in the algorithm box (Phase 5 step 4c-3b): text with maths typed
// visually. The text is as written (LaTeX); `$` opens a small maths field (MathLive) at
// the cursor, `$` or → at its end goes back to the text. Its value is the step's LaTeX,
// the maths as $…$.

import { MathfieldElement } from "mathlive";

import { tx } from "./text.js";
const ZW = "\u200B"; // lets the cursor sit beside a maths field; never written
const INLINE = /\$([^$]*)\$/g;
// A maths field sits in a span the text's editing treats as one unit (the field itself
// must stay editable: MathLive reads its own contenteditable).
const isMath = (node) => Boolean(node?.classList?.contains("sc-alg-mathbox"));

/**
 * The field. `onInput(value)` after each change; `onKey(event, where)` for the keys
 * the rows handle (Enter, Tab, Escape, Up, Down, Backspace at the start, → at the end),
 * `where` = { empty, atStart, atEnd }. Returns { el, value, setValue, focusAt,
 * isEmpty, atStart, atEnd }.
 */
export function stepField({ value = "", placeholder = "", label = "", spellcheck = true, onInput, onKey }) {
  const el = document.createElement("div");
  el.className = "sc-alg-field";
  el.contentEditable = "true";
  el.spellcheck = spellcheck;
  el.setAttribute("role", "textbox");
  el.setAttribute("aria-label", label);
  el.dataset.placeholder = placeholder;

  // Moving between the text and a maths field takes MathLive time (it focuses its own
  // input 60 ms after it is asked, and again after keys are typed into it from here):
  // keys typed meanwhile wait in a queue and are typed in order once the focus is where
  // they belong.
  const queue = [];
  let target = null; // the maths field keys go to; null: the text
  let switched = -1e9; // when the focus last moved between them
  let kept = null; // the text's cursor, put back if MathLive takes the focus late
  let running = false;
  // Busy until the focus is there: a maths field has it (the first can take most of a
  // second), or the text has had it long enough for MathLive not to take it back.
  const inMath = () => target && document.activeElement === target && target.hasFocus();
  const busy = () => running || queue.length > 0 || (target ? !inMath() : performance.now() - switched < 120);
  const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
  const keep = () => {
    const sel = window.getSelection();
    kept = sel.rangeCount && el.contains(sel.anchorNode) ? sel.getRangeAt(0).cloneRange() : kept;
  };
  async function ready() {
    for (let t = 0; t < 200; t++) {
      if (target) {
        if (inMath()) return;
        if (t % 10 === 9) target.focus();
      } else if (performance.now() - switched > 90) {
        if (document.activeElement === el) return;
        el.focus();
        if (kept) {
          const sel = window.getSelection();
          sel.removeAllRanges();
          sel.addRange(kept);
        }
      }
      await sleep(10);
    }
  }
  async function run() {
    if (running) return;
    running = true;
    try {
      while (queue.length) {
        await ready();
        const k = queue.shift();
        if (target) typeInMath(k);
        else typeInText(k);
        if (k.named && !el.contains(document.activeElement)) {
          // The key took the cursor to another row: the rest are typed there.
          handOff(queue.splice(0));
        }
      }
    } finally {
      running = false;
    }
  }
  const noWhere = { empty: false, atStart: false, atEnd: false };
  function typeInMath(k) {
    const mf = target;
    if (k.key === "$") return leaveMath(mf.parentNode, "after");
    if (k.named) return onKey?.(new KeyboardEvent("keydown", k), noWhere);
    if (k.key === "Backspace") {
      if (!mf.getValue("latex-unstyled").trim()) return removeMath(mf.parentNode);
      mf.executeCommand("deleteBackward");
      return;
    }
    mf.executeCommand(["typedText", k.key, { simulateKeystroke: true }]);
  }
  function typeInText(k) {
    if (k.key === "$") return void openMath();
    if (k.named) return onKey?.(new KeyboardEvent("keydown", k), where());
    if (k.key === "Backspace") document.execCommand("delete");
    else document.execCommand("insertText", false, k.key);
    keep();
  }
  function handOff(keys) {
    const active = document.activeElement;
    const field = active?.closest?.(".sc-alg-field");
    if (field?.sciribeType) return field.sciribeType(keys);
    if (active?.tagName === "INPUT") {
      const text = keys.filter((k) => !k.named && k.key.length === 1).map((k) => k.key).join("");
      active.setRangeText(text, active.selectionStart, active.selectionEnd, "end");
      active.dispatchEvent(new Event("input", { bubbles: true }));
    }
  }
  el.sciribeType = (keys) => {
    queue.push(...keys);
    run();
  };
  // A key while the focus moves: queued. True when it was.
  function queued(event) {
    if (!busy()) return false;
    event.preventDefault();
    event.stopPropagation();
    const named = ["Enter", "Tab", "Escape", "ArrowUp", "ArrowDown"].includes(event.key);
    if (named) queue.push({ key: event.key, shiftKey: event.shiftKey, named: true });
    else if (event.key === "Backspace" || (event.key.length === 1 && !event.metaKey && !event.ctrlKey)) queue.push({ key: event.key });
    run();
    return true;
  }

  function read() {
    let out = "";
    for (const node of el.childNodes) {
      if (isMath(node)) {
        const tex = node.mf.getValue("latex-unstyled").trim();
        if (tex) out += `$${tex}$`;
      } else out += (node.textContent || "").replaceAll(ZW, "");
    }
    return out.replace(/\u00a0/g, " ");
  }
  const changed = () => onInput?.(read());

  function makeMath(tex = "") {
    const wrap = document.createElement("span");
    wrap.className = "sc-alg-mathbox";
    wrap.contentEditable = "false";
    const mf = new MathfieldElement();
    wrap.mf = mf;
    wrap.append(mf);
    mf.className = "sc-alg-math";
    mf.mathVirtualKeyboardPolicy = "manual";
    mf.smartFence = true;
    mf.setAttribute("aria-label", tx("editor.step_field.maths"));
    mf.value = tex;
    mf.addEventListener("input", changed);
    // A click into it: keys go there.
    mf.addEventListener("focus", () => {
      if (!running) target = mf;
    });
    // Before MathLive has the key.
    mf.addEventListener(
      "keydown",
      (event) => {
        if (queued(event)) return;
        if (event.key === "$") {
          event.preventDefault();
          event.stopPropagation();
          leaveMath(wrap, "after");
        } else if (event.key === "Backspace" && !mf.getValue("latex-unstyled").trim()) {
          // An empty maths field goes, the cursor where it was.
          event.preventDefault();
          event.stopPropagation();
          removeMath(wrap);
        } else if (event.key === "Enter" && mf.mode === "latex") {
          // Enter puts in the command being typed (MathLive's own); a second one is the rows'.
        } else if (["Enter", "Tab", "Escape"].includes(event.key) && !(event.key === "Escape" && document.querySelector(".ui-menu-container, .ML__popover.is-visible"))) {
          event.preventDefault();
          event.stopPropagation();
          onKey?.(event, { empty: false, atStart: false, atEnd: false });
        }
      },
      true,
    );
    mf.addEventListener("keydown", (event) => event.stopPropagation());
    // At its ends, back to the text; up and down to the rows above and below.
    mf.addEventListener("move-out", (event) => {
      event.preventDefault();
      const dir = event.detail?.direction;
      if (dir === "forward") leaveMath(wrap, "after");
      else if (dir === "backward") leaveMath(wrap, "before");
      else onKey?.(new KeyboardEvent("keydown", { key: dir === "upward" ? "ArrowUp" : "ArrowDown" }), { empty: false, atStart: false, atEnd: false });
    });
    return wrap;
  }

  // Text nodes around each maths field, so the cursor can sit beside it.
  function tidy() {
    const kids = [...el.childNodes];
    kids.forEach((node, k) => {
      if (!isMath(node)) return;
      if (!kids[k - 1] || isMath(kids[k - 1])) node.before(document.createTextNode(ZW));
      if (!kids[k + 1] || isMath(kids[k + 1])) node.after(document.createTextNode(ZW));
    });
    if (![...el.childNodes].some(isMath) && !read()) el.replaceChildren();
  }

  function setValue(text) {
    const nodes = [];
    let last = 0;
    for (const m of text.matchAll(INLINE)) {
      if (m.index > last) nodes.push(document.createTextNode(text.slice(last, m.index)));
      nodes.push(makeMath(m[1]));
      last = m.index + m[0].length;
    }
    if (last < text.length) nodes.push(document.createTextNode(text.slice(last)));
    el.replaceChildren(...nodes);
    tidy();
  }

  const setCaret = (node, offset) => {
    const sel = window.getSelection();
    const range = document.createRange();
    range.setStart(node, offset);
    range.collapse(true);
    sel.removeAllRanges();
    sel.addRange(range);
  };
  // The cursor in the text just before or after a maths field.
  function caretBeside(mf, side) {
    el.focus();
    const text = side === "after" ? mf.nextSibling : mf.previousSibling;
    if (text?.nodeType === 3) setCaret(text, side === "after" ? (text.data.startsWith(ZW) ? 1 : 0) : text.data.length - (text.data.endsWith(ZW) ? 1 : 0));
    else setCaret(el, [...el.childNodes].indexOf(mf) + (side === "after" ? 1 : 0));
  }
  function placeAfter(node) {
    el.focus();
    if (node?.nodeType === 3) setCaret(node, node.data.length);
    else setCaret(el, 0);
  }
  function focusMath(wrap, end) {
    const mf = wrap.mf;
    target = mf;
    switched = performance.now();
    mf.focus();
    mf.executeCommand(end ? "moveToMathfieldEnd" : "moveToMathfieldStart");
  }
  // Back to the text, beside the maths field.
  function leaveMath(wrap, side) {
    // A command being typed (\gcd…) is put in first, as Enter would.
    if (wrap.mf.mode === "latex") wrap.mf.executeCommand(["complete", "accept-all"]);
    target = null;
    switched = performance.now();
    caretBeside(wrap, side);
    keep();
  }
  // An empty maths field goes, the cursor where it was.
  function removeMath(wrap) {
    const before = wrap.previousSibling;
    wrap.remove();
    tidy();
    target = null;
    switched = performance.now();
    placeAfter(before);
    keep();
    changed();
  }
  // A maths field at the cursor (what is selected goes in it), the cursor in it.
  function openMath() {
    const sel = window.getSelection();
    const range = sel.rangeCount && el.contains(sel.anchorNode) ? sel.getRangeAt(0) : null;
    const picked = range && !range.collapsed ? range.toString().replaceAll(ZW, "") : "";
    if (range) range.deleteContents();
    const wrap = makeMath(picked);
    if (range) range.insertNode(wrap);
    else el.append(wrap);
    tidy();
    focusMath(wrap, true);
    changed();
    return wrap;
  }

  // Where the cursor is in the text: what is before and after it.
  function around() {
    const sel = window.getSelection();
    if (!sel.rangeCount || !el.contains(sel.anchorNode)) return null;
    const caret = sel.getRangeAt(0);
    const before = document.createRange();
    before.setStart(el, 0);
    before.setEnd(caret.startContainer, caret.startOffset);
    const after = document.createRange();
    after.setStart(caret.endContainer, caret.endOffset);
    after.setEnd(el, el.childNodes.length);
    const side = (range) => {
      const frag = range.cloneContents();
      return { text: frag.textContent.replaceAll(ZW, ""), maths: frag.querySelectorAll("math-field").length };
    };
    return { collapsed: caret.collapsed, before: side(before), after: side(after), caret };
  }
  const atStart = () => {
    const a = around();
    return Boolean(a?.collapsed && !a.before.text && !a.before.maths);
  };
  const atEnd = () => {
    const a = around();
    return Boolean(a?.collapsed && !a.after.text && !a.after.maths);
  };
  const isEmpty = () => !read();
  const where = () => ({ empty: isEmpty(), atStart: atStart(), atEnd: atEnd() });
  // The maths field right beside the cursor (only zero-width spaces between), if any.
  function mathBeside(dir) {
    const a = around();
    if (!a?.collapsed) return null;
    let { startContainer: node, startOffset: offset } = a.caret;
    if (node.nodeType === 3) {
      const rest = dir === "after" ? node.data.slice(offset) : node.data.slice(0, offset);
      if (rest.replaceAll(ZW, "")) return null;
      const next = dir === "after" ? node.nextSibling : node.previousSibling;
      return isMath(next) ? next : null;
    }
    const next = node.childNodes[dir === "after" ? offset : offset - 1];
    return isMath(next) ? next : null;
  }

  function focusAt(side = "end") {
    target = null;
    if (side === "end" && isMath(el.lastChild?.previousSibling) && el.lastChild.data === ZW) {
      el.focus();
      setCaret(el.lastChild, 1);
      return;
    }
    el.focus();
    if (side === "start") setCaret(el, 0);
    else setCaret(el, el.childNodes.length);
  }

  el.addEventListener("keydown", (event) => {
    if (event.target?.closest?.(".sc-alg-mathbox")) return;
    event.stopPropagation();
    if (queued(event)) return;
    if (event.key === "$") {
      // Maths at the cursor.
      event.preventDefault();
      openMath();
      return;
    }
    if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
      const mf = mathBeside(event.key === "ArrowRight" ? "after" : "before");
      if (mf && !event.shiftKey) {
        event.preventDefault();
        focusMath(mf, event.key === "ArrowLeft");
        return;
      }
    }
    if (event.key === "Backspace" && !event.metaKey && !event.altKey) {
      const mf = mathBeside("before");
      if (mf) {
        // Into the maths before the cursor, at its end, as Word does.
        event.preventDefault();
        focusMath(mf, true);
        return;
      }
    }
    onKey?.(event, where());
  });
  el.addEventListener("focusin", (event) => {
    if (event.target === el && !running) target = null;
  });
  el.addEventListener("input", () => {
    tidy();
    changed();
  });
  el.addEventListener("paste", (event) => {
    // Plain text, on one line; maths in it ($…$) made maths fields.
    event.preventDefault();
    const text = (event.clipboardData?.getData("text/plain") || "").replace(/\s*\n\s*/g, " ");
    const sel = window.getSelection();
    const range = sel.rangeCount && el.contains(sel.anchorNode) ? sel.getRangeAt(0) : null;
    const node = document.createTextNode(text);
    if (range) {
      range.deleteContents();
      range.insertNode(node);
    } else el.append(node);
    if (INLINE.test(text)) {
      INLINE.lastIndex = 0;
      setValue(read());
      focusAt("end");
    } else {
      tidy();
      setCaret(node, node.data.length);
    }
    changed();
  });

  setValue(value);
  return { el, value: read, setValue, focusAt, isEmpty, atStart, atEnd };
}
