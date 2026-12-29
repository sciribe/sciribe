// Citation keys completed in the LaTeX view (PLAN.md §3, step 1a): typing inside
// \cite{…} (\citep, \citet, \parencite, \textcite, \nocite… too) lists the paper's
// references that match what is typed so far, by key, author, year or title. ↑ ↓ choose,
// Enter or Tab puts the key in, Esc closes; a click works too. Our own list, as
// NiceGUI's CodeMirror comes without CodeMirror's autocompletion.

const CITE = /\\(?:no)?cite[a-zA-Z]*\*?\s*(?:\[[^\]\n]*\]\s*){0,2}\{([^}\n]*)$/;
const MOST = 8;

// The \cite{…} the cursor is in, from the text before it: the part being typed (after
// the last comma), where it starts, and the keys already there.
export function citeContext(before, at) {
  const match = CITE.exec(before);
  if (!match) return null;
  const inside = match[1];
  const comma = inside.lastIndexOf(",");
  const typed = inside.slice(comma + 1);
  const lead = typed.length - typed.trimStart().length;
  return {
    prefix: typed.trimStart(),
    from: at - typed.length + lead,
    others: inside.slice(0, comma + 1).split(",").map((k) => k.trim()).filter(Boolean),
  };
}

// The references matching `prefix`: keys starting with it first, then any whose key,
// authors, year or title hold it; those already cited here left out.
export function citeMatches(references, prefix, others = []) {
  const p = prefix.toLowerCase();
  const left = references.filter((r) => !others.includes(r.id));
  const starts = left.filter((r) => r.id.toLowerCase().startsWith(p));
  const holds = left.filter(
    (r) => !starts.includes(r) && [r.id, r.authors, r.year, r.title].join(" ").toLowerCase().includes(p),
  );
  return [...starts, ...holds].slice(0, MOST);
}

export function attachCiteCompletion(view, CM, references) {
  let box = null;
  let items = [];
  let active = 0;
  let context = null;
  let dismissed = -1; // Esc: closed until the typing moves to another key

  const close = () => {
    box?.remove();
    box = null;
    items = [];
  };

  function accept(index) {
    const item = items[index];
    if (!item || !context) return false;
    const at = view.state.selection.main.head;
    // The \cite closed after the key when nothing closes it yet; the cursor after it.
    const next = view.state.sliceDoc(at, at + 1);
    const insert = next === "}" || next === "," ? item.id : `${item.id}}`;
    view.dispatch({
      changes: { from: context.from, to: at, insert },
      selection: { anchor: context.from + insert.length + (next === "}" ? 1 : 0) },
      userEvent: "input.complete",
    });
    close();
    return true;
  }

  function draw() {
    box.replaceChildren();
    items.forEach((item, i) => {
      const row = document.createElement("div");
      row.className = "sc-cite-item" + (i === active ? " active" : "");
      row.setAttribute("role", "option");
      const key = document.createElement("span");
      key.className = "sc-cite-key";
      key.textContent = item.id;
      const about = document.createElement("span");
      about.className = "sc-cite-about";
      about.textContent = [[item.authors, item.year].filter(Boolean).join(" · "), item.title].filter(Boolean).join(" — ");
      about.title = about.textContent;
      row.append(key, about);
      row.addEventListener("mousedown", (e) => e.preventDefault()); // keep the focus
      row.addEventListener("click", () => accept(i));
      box.append(row);
    });
  }

  function update() {
    const sel = view.state.selection.main;
    if (!sel.empty || !view.hasFocus) return close();
    const line = view.state.doc.lineAt(sel.head);
    context = citeContext(line.text.slice(0, sel.head - line.from), sel.head);
    if (!context || context.from === dismissed) return close();
    dismissed = -1;
    const found = citeMatches(references(), context.prefix, context.others);
    // Nothing to offer, or the key typed is complete already.
    if (!found.length || (found.length === 1 && found[0].id === context.prefix)) return close();
    if (found.map((f) => f.id).join() !== items.map((f) => f.id).join()) active = 0;
    items = found;
    if (!box) {
      box = document.createElement("div");
      box.className = "sc-cite-menu";
      box.setAttribute("role", "listbox");
      document.body.append(box);
    }
    draw();
    const at = view.coordsAtPos(context.from);
    if (at) {
      box.style.left = `${Math.min(at.left, window.innerWidth - 440)}px`;
      const below = at.bottom + 4;
      box.style.top = below + box.offsetHeight > window.innerHeight ? `${at.top - box.offsetHeight - 4}px` : `${below}px`;
    }
  }

  const move = (step) => () => {
    if (!box) return false;
    active = (active + step + items.length) % items.length;
    draw();
    return true;
  };
  const keys = CM.Prec.highest(
    CM.keymap.of([
      { key: "ArrowDown", run: move(1) },
      { key: "ArrowUp", run: move(-1) },
      { key: "Enter", run: () => (box ? accept(active) : false) },
      { key: "Tab", run: () => (box ? accept(active) : false) },
      {
        key: "Escape",
        run: () => {
          if (!box) return false;
          dismissed = context?.from ?? -1;
          close();
          return true;
        },
      },
    ]),
  );
  view.dispatch({
    effects: CM.StateEffect.appendConfig.of([
      keys,
      CM.EditorView.updateListener.of((u) => {
        if (u.docChanged || u.selectionSet || u.focusChanged) requestAnimationFrame(update);
      }),
      CM.EditorView.domEventHandlers({ blur: () => void close(), scroll: () => void close() }),
    ]),
  });
  return { close, refresh: update };
}
