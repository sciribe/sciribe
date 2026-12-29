import { tx } from "./text.js";
// Insert citation (PLAN.md §3, step 1d; ⌘⇧C, Insert → Citation, the toolbar's button):
// a search box at the cursor over the paper's references, by author, title, year or
// key. Enter or a click cites the chosen one; Esc closes. The same box serves both
// views; each puts the citation in its own way (a chip, or \cite{…}).

const MOST = 50;

/** The references matching every word typed, in the paper's order (authors, year). */
export function pickMatches(references, query) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return references.slice(0, MOST);
  return references
    .filter((r) => {
      const text = [r.id, r.authors, r.year, r.title].join(" ").toLowerCase();
      return words.every((w) => text.includes(w));
    })
    .slice(0, MOST);
}

/**
 * The search box. `open(rect)` shows it under the cursor's rectangle; `references()`
 * gives { id, authors, year, title }; `onPick(key)` cites; `onAdd()` opens Add
 * reference (a paper not in the list yet); `onClose()` gives the focus back.
 */
export function createCitePicker({ references, onPick, onAdd, onClose }) {
  let box = null;
  let input = null;
  let list = null;
  let shown = [];
  let active = 0;

  function close(refocus = true) {
    if (!box) return;
    box.remove();
    box = null;
    document.removeEventListener("mousedown", outside, true);
    if (refocus) onClose?.();
  }

  function outside(event) {
    if (box && !box.contains(event.target)) close(false);
  }

  function pick(i) {
    const item = shown[i];
    if (!item) return;
    close();
    onPick(item.id);
  }

  function draw() {
    shown = pickMatches(references(), input.value);
    active = Math.min(active, Math.max(shown.length - 1, 0));
    list.replaceChildren();
    if (!shown.length) {
      const empty = document.createElement("div");
      empty.className = "sc-pick-empty";
      empty.textContent = references().length ? tx("editor.cite_picker.no_reference_matches") : tx("editor.cite_picker.no_references_yet");
      list.append(empty);
    }
    shown.forEach((r, i) => {
      const row = document.createElement("div");
      row.className = "sc-pick-item" + (i === active ? " active" : "");
      const who = document.createElement("div");
      who.className = "sc-pick-who";
      who.textContent = [r.authors || tx("editor.cite_picker.no_author"), r.year].filter(Boolean).join(" · ");
      const key = document.createElement("span");
      key.className = "sc-cite-key";
      key.textContent = r.id;
      who.append(key);
      const title = document.createElement("div");
      title.className = "sc-pick-title";
      title.textContent = r.title || "";
      title.title = r.title || ""; // one line here; the whole title on hover
      row.append(who, title);
      row.addEventListener("mousedown", (event) => {
        event.preventDefault();
        pick(i);
      });
      row.addEventListener("mousemove", () => {
        if (active === i) return;
        active = i;
        list.querySelectorAll(".sc-pick-item").forEach((el, j) => el.classList.toggle("active", j === i));
      });
      list.append(row);
    });
    list.querySelector(".active")?.scrollIntoView({ block: "nearest" });
  }

  function open(rect) {
    close(false);
    box = document.createElement("div");
    box.className = "sc-cite-menu sc-pick";
    input = document.createElement("input");
    input.className = "sc-pick-input";
    input.placeholder = tx("editor.cite_picker.search_by_author_title_or");
    input.spellcheck = false;
    list = document.createElement("div");
    list.className = "sc-pick-list";
    const foot = document.createElement("button");
    foot.className = "sc-pick-add";
    foot.textContent = tx("editor.cite_picker.add_reference");
    foot.addEventListener("mousedown", (event) => {
      event.preventDefault();
      close(false);
      onAdd?.();
    });
    box.append(input, list, foot);
    document.body.append(box);
    const width = 460;
    const left = Math.max(8, Math.min(rect.left, window.innerWidth - width - 8));
    const below = rect.bottom + 6;
    box.style.left = `${left}px`;
    // Below the line, or above it when there is no room.
    const room = window.innerHeight - below;
    if (room < 260 && rect.top > room) box.style.bottom = `${window.innerHeight - rect.top + 6}px`;
    else box.style.top = `${below}px`;
    input.addEventListener("input", () => {
      active = 0;
      draw();
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (!shown.length) return;
        active = (active + (event.key === "ArrowDown" ? 1 : -1) + shown.length) % shown.length;
        draw();
      } else if (event.key === "Enter" || event.key === "Tab") {
        event.preventDefault();
        pick(active);
      } else if (event.key === "Escape") {
        event.preventDefault();
        close();
      }
      event.stopPropagation();
    });
    document.addEventListener("mousedown", outside, true);
    active = 0;
    draw();
    input.focus();
  }

  return { open, close, isOpen: () => !!box };
}

// ---------------------------------------------------------------- the Word view

const CITE_SOURCE = /^\\(cite[A-Za-z]*\*?)\s*((?:\[[^\]]*\]\s*){0,2})\{([^}]*)\}$/;

/** \cite{a} with a key added: \cite{a,b} (a key already there is left). */
export function withKey(source, key) {
  const m = CITE_SOURCE.exec(source);
  if (!m) return null;
  const keys = m[3].split(",").map((k) => k.trim()).filter(Boolean);
  if (keys.includes(key)) return source;
  return `\\${m[1]}${m[2]}{${[...keys, key].join(",")}}`;
}

/**
 * A citation at the cursor in the Word view: added to the chip just before the cursor
 * (\cite{a} → \cite{a,b}, so citing twice in a row makes one citation), or a new chip,
 * with a space before it when it follows a word. Tracked like any edit.
 */
export function insertCitation(editor, key) {
  const { state } = editor;
  const at = state.selection.to;
  const $at = state.doc.resolve(at);
  const before = $at.nodeBefore;
  if (before?.type.name === "latexInline" && !before.marks.some((m) => m.type.name === "deletion")) {
    const source = withKey(before.attrs.source, key);
    if (source && source !== before.attrs.source) {
      const node = state.schema.nodes.latexInline.create({ source }, null, before.marks.filter((m) => m.type.name !== "insertion"));
      editor.chain().focus().command(({ tr }) => {
        tr.replaceWith(at - before.nodeSize, at, node);
        return true;
      }).run();
      return;
    }
    if (source) return editor.commands.focus(); // already cited there
  }
  const chip = { type: "latexInline", attrs: { source: `\\cite{${key}}` } };
  const text = before?.isText ? before.text : "";
  const space = text && !/\s$/.test(text);
  editor
    .chain()
    .focus()
    .setTextSelection(at)
    .insertContent(space ? [{ type: "text", text: " " }, chip] : [chip])
    .run();
}

// --------------------------------------------------------------- the LaTeX view

const OPEN_CITE = /\\(?:no)?cite[a-zA-Z]*\*?\s*(?:\[[^\]\n]*\]\s*){0,2}\{([^}\n]*)$/;
const CLOSED_CITE = /\\(?:no)?cite[a-zA-Z]*\*?\s*(?:\[[^\]\n]*\]\s*){0,2}\{([^}\n]*)\}$/;

/**
 * What to change in the LaTeX for a citation at `at`: inside \cite{…}, or just after
 * one, the key joins it; otherwise ~\cite{key} (a space before it kept as it is).
 */
export function latexCitation(text, at, key) {
  const before = text.slice(Math.max(0, at - 300), at);
  const open = OPEN_CITE.exec(before);
  if (open) {
    const keys = open[1].split(",").map((k) => k.trim()).filter(Boolean);
    if (keys.includes(key)) return null;
    const inside = open[1];
    const sep = inside.trim() && !/,\s*$/.test(inside) ? "," : "";
    return { from: at, insert: `${sep}${key}` };
  }
  const closed = CLOSED_CITE.exec(before);
  if (closed) {
    const keys = closed[1].split(",").map((k) => k.trim()).filter(Boolean);
    if (keys.includes(key)) return null;
    return { from: at - 1, insert: `${closed[1].trim() ? "," : ""}${key}` };
  }
  const prev = before.slice(-1);
  const tie = prev && !/\s|[({[~]/.test(prev) ? "~" : "";
  return { from: at, insert: `${tie}\\cite{${key}}` };
}
