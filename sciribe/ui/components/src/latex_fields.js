import { tx } from "./text.js";
// The opening fields in the LaTeX view (PLAN.md §2.2.2): "+ Abstract" buttons at the
// right edge where a missing field goes, and "Edit authors" beside \author, as in the
// Word view. The title, abstract and keywords are written here; the authors go
// through the author form (Python), which rewrites their LaTeX.
//
// CM is NiceGUI's CodeMirror module (the same copy as the editor's).

const FIELD_ORDER = ["title", "authors", "abstract", "keywords"];
const MAKETITLE = "\\maketitle";
// What ends the opening (\maketitle, elsarticle's \end{frontmatter}) and what starts
// it (\begin{frontmatter}), as the template writes them (step 7d-1).
const closing = (fields) => Object.values(fields)[0]?.maketitle || MAKETITLE;
const opening = (fields) => Object.values(fields)[0]?.openingBegin || "";

// LaTeX special characters in a label typed by the user.
function escape(text) {
  return text.replace(/[\\{}#$%&_~^]/g, (c) =>
    c === "\\" ? "\\textbackslash{}" : c === "~" ? "\\textasciitilde{}" : c === "^" ? "\\textasciicircum{}" : `\\${c}`,
  );
}

function openEnvironments(text) {
  const clean = text.replace(/(^|[^\\])%.*$/gm, "$1");
  // elsarticle's frontmatter, around the opening's fields, doesn't hold them together.
  return (clean.match(/\\begin\{(?!frontmatter\})/g) || []).length - (clean.match(/\\end\{(?!frontmatter\})/g) || []).length;
}

// The body's chunks as the parser splits them (core/latex/parser.py split_chunks):
// separated by blank lines, an environment holding blank lines kept in one piece.
function chunks(doc, from, to) {
  const out = [];
  const blank = /\n[ \t]*\n/g;
  let start = from;
  let pendingStart = null;
  const text = doc.slice(from, to);
  const cuts = [...text.matchAll(blank)].map((m) => ({ at: from + m.index, next: from + m.index + m[0].length }));
  cuts.push({ at: to, next: to });
  for (const cut of cuts) {
    const s = pendingStart ?? start;
    if (openEnvironments(doc.slice(s, cut.at)) > 0 && cut.at < to) {
      pendingStart = s;
      start = cut.next;
      continue;
    }
    pendingStart = null;
    let a = s;
    let b = cut.at;
    while (a < b && /\s/.test(doc[a])) a++;
    while (b > a && /\s/.test(doc[b - 1])) b--;
    if (b > a) out.push({ from: a, to: b, text: doc.slice(a, b) });
    start = cut.next;
  }
  return out;
}

// Which field a chunk is, if any.
function fieldOf(text, fields) {
  const begin = opening(fields);
  if (begin && text.startsWith(begin)) text = text.slice(begin.length).trimStart();
  if (/^\\title\s*\{/.test(text)) return "title";
  if (/^\\author\s*(\[[^\]]*\])?\s*\{/.test(text)) return "authors";
  if (/^\\begin\{abstract\}/.test(text)) return "abstract";
  const env = fields.keywords?.environment;
  const command = fields.keywords?.command;
  if (command && new RegExp(`^\\\\${command}\\s*\\{`).test(text)) return "keywords";
  if (!command && env && text.startsWith(`\\begin{${env}}`)) return "keywords";
  return null;
}

// The fields at the top of the body, as the sync reads them (only at the top, in
// order, once each): { key: { from, to, text } }, and where the body starts.
export function fieldsInLatex(doc, fields) {
  const begin = doc.indexOf("\\begin{document}");
  const end = doc.lastIndexOf("\\end{document}");
  if (begin < 0 || end < 0) return null;
  const start = begin + "\\begin{document}".length;
  const present = {};
  let rank = -1;
  for (const chunk of chunks(doc, start, end)) {
    const key = fieldOf(chunk.text, fields);
    if (!key || FIELD_ORDER.indexOf(key) <= rank) break;
    rank = FIELD_ORDER.indexOf(key);
    present[key] = chunk;
  }
  return { start, present };
}

// Where a missing field goes: after the field before it, or at the top. Title and
// authors (acmart: every field) go before a \maketitle that ends the field before them.
function slotFor(key, layout, fields) {
  const rank = FIELD_ORDER.indexOf(key);
  const before = fields[key]?.beforeMaketitle ?? rank <= 1;
  const end = closing(fields);
  let pos = layout.start;
  // The first field goes inside the opening's start (\begin{frontmatter}).
  const begin = opening(fields);
  const first = Object.values(layout.present).sort((a, b) => a.from - b.from)[0];
  if (begin && first?.text.startsWith(begin)) pos = first.from + begin.length;
  for (const k of FIELD_ORDER.slice(0, rank).reverse()) {
    const chunk = layout.present[k];
    if (!chunk) continue;
    pos = chunk.to;
    if (before && chunk.text.endsWith(end)) {
      pos = chunk.to - end.length;
      while (/\s/.test(chunk.text[pos - chunk.from - 1])) pos--;
    }
    break;
  }
  return { pos };
}

// Where a field is in the LaTeX text, or where it would go while it isn't there
// (its "+ Field" button); null without \begin{document}.
export function fieldPlace(doc, fields, key) {
  const layout = fieldsInLatex(doc, fields);
  if (!layout) return null;
  return layout.present[key]?.from ?? slotFor(key, layout, fields).pos;
}

// The LaTeX a "+ Field" button writes, and where the cursor goes in it.
function fieldLatex(key, fields, layout) {
  const info = fields[key] || {};
  const command = info.labelStyle === "heading" ? "sclabelheading" : "sclabel"; // step 7a-2d
  const label = info.labelText ? `\\${command}{${escape(info.labelText)}}` : "";
  if (key === "title") {
    const end = closing(fields);
    const maketitle = Object.values(layout.present).some((c) => c.text.endsWith(end));
    const begin = opening(fields) && !maketitle ? `${opening(fields)}\n` : "";
    return {
      text: `${begin}\\title{}${maketitle ? "" : `\n${end}`}`,
      cursor: begin.length + "\\title{".length,
    };
  }
  if (key === "keywords" && info.command) {
    const open = `\\${info.command}{${label}`;
    return { text: `${open}}`, cursor: open.length };
  }
  const env = key === "abstract" ? "abstract" : info.environment;
  const open = `\\begin{${env}}\n${label}`;
  return { text: `${open}\n\\end{${env}}`, cursor: open.length };
}

// The menu of the "Edit authors" button: each author, and "+ Add author".
let menuEl = null;
function closeMenu() {
  menuEl?.remove();
  menuEl = null;
  document.removeEventListener("mousedown", onOutside, true);
}
function onOutside(event) {
  if (menuEl && !menuEl.contains(event.target)) closeMenu();
}
function openMenu(anchor, items) {
  closeMenu();
  menuEl = document.createElement("div");
  menuEl.className = "sc-cm-menu";
  menuEl.setAttribute("role", "menu");
  for (const item of items) {
    const b = document.createElement("button");
    b.type = "button";
    b.setAttribute("role", "menuitem");
    b.textContent = item.label;
    b.addEventListener("click", () => {
      closeMenu();
      item.action();
    });
    menuEl.append(b);
  }
  const rect = anchor.getBoundingClientRect();
  menuEl.style.top = `${rect.bottom + 4}px`;
  menuEl.style.left = `${Math.max(8, rect.right - 200)}px`;
  document.body.append(menuEl);
  document.addEventListener("mousedown", onOutside, true);
}

function button(text, title, onClick) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = text;
  b.title = title;
  b.addEventListener("mousedown", (e) => e.preventDefault());
  b.addEventListener("click", (e) => {
    e.stopPropagation();
    onClick(b);
  });
  return b;
}

// Adds the buttons to the LaTeX view. options: fields (the template's, as the Word
// view gets them), authors() (the authors field's { data, source } or null) and
// onFieldAction (as the Word view's authors cards: kind "author" or "form", with
// latex: true). Returns { refresh } to redraw after the authors change.
export function attachLatexFields(view, CM, { fields, authors, onFieldAction, references }) {
  const refreshEffect = CM.StateEffect.define();

  // + References before \end{document} (PLAN.md §3, step 2), greyed until the body
  // cites one of the paper's references; it writes the section as Sciribe does.
  class ReferencesWidget extends CM.WidgetType {
    constructor(enabled, name) {
      super();
      this.enabled = enabled;
      this.name = name;
    }
    eq(other) {
      return other.enabled === this.enabled && other.name === this.name;
    }
    toDOM(editorView) {
      const row = document.createElement("div");
      row.className = "sc-cm-field-add sc-refs-add";
      const add = button(
        `+ ${this.name}`,
        this.enabled ? tx("editor.latex_fields.add_the_section", { value: this.name.toLowerCase() }) : tx("editor.latex_fields.cite_a_paper_from_the"),
        () => {
          if (!this.enabled) return;
          const doc = editorView.state.doc.toString();
          const end = doc.lastIndexOf("\\end{document}");
          if (end < 0) return;
          const text = references().latex();
          const before = doc.slice(0, end).replace(/\s*$/, "");
          editorView.dispatch({
            changes: { from: before.length, to: end, insert: `\n\n${text}\n\n` },
            scrollIntoView: true,
          });
          editorView.focus();
        },
      );
      add.setAttribute("aria-disabled", this.enabled ? "false" : "true");
      row.append(add);
      return row;
    }
    ignoreEvent() {
      return true;
    }
  }

  class AddWidget extends CM.WidgetType {
    constructor(keys) {
      super();
      this.keys = keys;
    }
    eq(other) {
      const sig = (w) => w.keys.map((k) => k + (fields[k]?.required ? "!" : "")).join();
      return sig(other) === sig(this);
    }
    toDOM(editorView) {
      const row = document.createElement("div");
      row.className = "sc-cm-field-add";
      for (const key of this.keys) {
        const name = fields[key]?.name || key;
        const b = button(`+ ${name}`, tx("editor.latex_fields.add_the", { value: name.toLowerCase() }), () => addField(editorView, key));
        // A field the venue requires, amber (step 7a-2d).
        if (fields[key]?.required) {
          b.classList.add("sc-required");
          b.title = tx("editor.latex_fields.required_by_add_the", { value: fields[key].requiredBy || "the template", value_2: name.toLowerCase() });
        }
        row.append(b);
      }
      return row;
    }
    ignoreEvent() {
      return true;
    }
  }

  class AuthorsWidget extends CM.WidgetType {
    constructor(state) {
      super();
      this.state = state;
    }
    eq(other) {
      return JSON.stringify(other.state) === JSON.stringify(this.state);
    }
    toDOM() {
      const span = document.createElement("span");
      span.className = "sc-cm-authors";
      const { names, hand } = this.state;
      if (hand) {
        span.append(
          button(tx("editor.latex_fields.use_the_form_again"), tx("editor.latex_fields.replace_this_latex_with_the"), () =>
            onFieldAction({ kind: "form", latex: true }),
          ),
        );
      } else {
        span.append(
          button(tx("editor.latex_fields.edit_authors"), tx("editor.latex_fields.edit_an_author_with_the"), (anchor) =>
            openMenu(anchor, [
              ...names.map((name, index) => ({
                label: name,
                action: () => onFieldAction({ kind: "author", index, latex: true }),
              })),
              { label: tx("editor.latex_fields.add_author"), action: () => onFieldAction({ kind: "author", index: -1, latex: true }) },
            ]),
          ),
        );
      }
      return span;
    }
    ignoreEvent() {
      return true;
    }
  }

  function addField(editorView, key) {
    if (key === "authors") {
      onFieldAction({ kind: "author", index: -1, latex: true });
      return;
    }
    const doc = editorView.state.doc.toString();
    const layout = fieldsInLatex(doc, fields);
    if (!layout || layout.present[key]) return;
    const { pos } = slotFor(key, layout, fields);
    const { text, cursor } = fieldLatex(key, fields, layout);
    const insert = `\n\n${text}`;
    editorView.dispatch({
      changes: { from: pos, insert },
      selection: { anchor: pos + 2 + cursor },
      scrollIntoView: true,
    });
    editorView.focus();
  }

  function decorations(state) {
    const doc = state.doc.toString();
    const layout = fieldsInLatex(doc, fields);
    if (!layout) return CM.Decoration.none;
    const slots = new Map(); // pos -> [keys]
    for (const key of FIELD_ORDER) {
      if (!fields[key] || layout.present[key]) continue;
      const { pos } = slotFor(key, layout, fields);
      const line = state.doc.lineAt(pos);
      const at = line.to; // the end of the line the field follows
      slots.set(at, [...(slots.get(at) || []), key]);
    }
    const ranges = [...slots.entries()]
      .sort((a, b) => a[0] - b[0])
      .map(([pos, keys]) => CM.Decoration.widget({ widget: new AddWidget(keys), block: true, side: 1 }).range(pos));
    const chunk = layout.present.authors;
    const info = authors();
    if (chunk && info) {
      const names = (info.data?.authors || []).map((a) => a.name).filter((n) => n && n.trim());
      const line = state.doc.lineAt(chunk.from);
      const widget = new AuthorsWidget({ names, hand: !!info.source });
      ranges.push(CM.Decoration.widget({ widget, side: 1 }).range(line.to));
    }
    const refs = references?.();
    const end = doc.lastIndexOf("\\end{document}");
    const body = doc.slice(doc.indexOf("\\begin{document}"), end);
    if (refs && end >= 0 && !/\\bibliography\s*\{/.test(body)) {
      const widget = new ReferencesWidget(refs.cites(body), refs.name);
      ranges.push(CM.Decoration.widget({ widget, block: true, side: -1 }).range(state.doc.lineAt(end).from));
    }
    ranges.sort((a, b) => a.from - b.from);
    return CM.Decoration.set(ranges, true);
  }

  const field = CM.StateField.define({
    create: (state) => decorations(state),
    update(value, tr) {
      if (tr.docChanged || tr.effects.some((e) => e.is(refreshEffect))) return decorations(tr.state);
      return value;
    },
    provide: (f) => CM.EditorView.decorations.from(f),
  });
  view.dispatch({ effects: CM.StateEffect.appendConfig.of([field]) });
  return {
    refresh: () => view.dispatch({ effects: refreshEffect.of(null) }),
  };
}
