// The AI toolbar that floats above selected text (PLAN.md §2.4, mockup).
// Actions that leave the text unchanged are grouped apart from those that
// change it. Actions not built yet are shown greyed out with a note.
// Cut, Copy and Paste are in the right-click menu (context_menu.js).

import { isBlockOnly } from "./ai_blocks.js";

import { tx } from "./text.js";
const AI_GROUPS = [
  {
    label: tx("editor.selection_toolbar.keeps_text"),
    actions: [
      { id: "explain", label: tx("editor.selection_toolbar.explain"), title: tx("editor.selection_toolbar.explain_the_text_in_the") },
      { id: "find_citations", label: tx("editor.selection_toolbar.find_citations"), title: tx("editor.selection_toolbar.papers_for_the_claims_as"), textOnly: true },
    ],
  },
  {
    label: tx("editor.selection_toolbar.changes_text"),
    textOnly: true,
    actions: [
      { id: "elaborate", label: tx("editor.selection_toolbar.elaborate"), title: tx("editor.selection_toolbar.expand_the_text_the_result") },
      { id: "refine", label: tx("editor.selection_toolbar.refine"), title: tx("editor.selection_toolbar.improve_clarity_flow_and_grammar") },
      { id: "refine_cite", label: tx("editor.selection_toolbar.refine_cite"), title: tx("editor.selection_toolbar.refine_with_papers_found_for") },
    ],
  },
  { actions: [{ id: "ask", label: tx("editor.selection_toolbar.ask"), accent: true, title: tx("editor.selection_toolbar.a_question_or_a_change") }] },
];

// A block alone selected (a chart, an equation…: Phase 5 step 6a-1b) offers only the
// actions marked for blocks, Explain and Ask: the others rewrite text or cite in it.

// What the toolbar needs from an editor (the Word view's TipTap editor, or the LaTeX
// view's CodeMirror, latex_ai.js): its selection, focus, the screen place of a
// position, and a call on each change of selection or focus.
export function tiptapHost(editor) {
  return {
    // A LaTeX piece selected as a whole has no text for the AI: no toolbar (it is
    // edited in the LaTeX view). Blocks (an equation, a chart) get Explain and Ask.
    selection: () => {
      const selection = editor.state.selection;
      const name = selection.node?.type.name;
      return name === "latexInline" ? { ...selection, empty: true, from: selection.from, to: selection.to } : selection;
    },
    blockOnly: () => isBlockOnly(editor.state.doc, editor.state.selection.from, editor.state.selection.to),
    focused: () => editor.isFocused,
    editable: () => editor.isEditable,
    asking: () => editor.sciribeAsk?.isOpen(),
    coords: (pos) => editor.view.coordsAtPos(pos),
    subscribe(update) {
      editor.on("selectionUpdate", update);
      editor.on("focus", update);
      editor.on("blur", () => setTimeout(update, 0));
    },
  };
}

export function createSelectionToolbar(host, onAction) {
  const buttons = {}; // the built actions: their buttons and usual tooltips
  let offline = {}; // action -> why it can't run now (PLAN.md §2.8)
  let notes = {}; // action -> what clicking does instead (a free key to set up, step 8c-2c)
  const bar = document.createElement("div");
  bar.className = "sc-ai-toolbar";
  bar.setAttribute("role", "toolbar");
  bar.setAttribute("aria-label", tx("editor.selection_toolbar.ai_actions_for_the_selection"));
  const textOnly = []; // left out for a block alone
  AI_GROUPS.forEach((group, index) => {
    if (index > 0) {
      const sep = Object.assign(document.createElement("span"), { className: "sc-ai-sep" });
      if (group.textOnly) textOnly.push(sep);
      bar.appendChild(sep);
    }
    if (group.label) {
      const label = Object.assign(document.createElement("span"), { className: "sc-ai-group", textContent: group.label });
      if (group.textOnly) textOnly.push(label);
      bar.appendChild(label);
    }
    for (const action of group.actions) {
      const button = document.createElement("button");
      if (group.textOnly || action.textOnly) textOnly.push(button);
      button.type = "button";
      button.className = "sc-tb" + (action.accent ? " sc-accent" : "");
      button.textContent = action.label;
      if (action.soon) {
        button.classList.add("sc-soon");
        button.setAttribute("aria-disabled", "true");
        button.title = action.soon;
      } else if (action.title) {
        button.title = action.title;
      }
      // Keep the selection: don't let the button take the focus.
      button.addEventListener("mousedown", (event) => event.preventDefault());
      button.addEventListener("click", () => {
        if (!action.soon && !offline[action.id]) onAction(action.id);
      });
      if (!action.soon) buttons[action.id] = { button, title: button.title };
      bar.appendChild(button);
    }
  });
  document.body.appendChild(bar);

  let busy = false;
  let hovering = false;
  bar.addEventListener("mouseenter", () => (hovering = true));
  bar.addEventListener("mouseleave", () => (hovering = false));

  const update = () => {
    const selection = host.selection();
    const asking = host.asking(); // Ask's box takes its place
    const show = !busy && !asking && !selection.empty && (host.focused() || hovering) && host.editable();
    if (!show) {
      bar.style.display = "none";
      return;
    }
    const blockOnly = Boolean(host.blockOnly?.());
    for (const el of textOnly) el.style.display = blockOnly ? "none" : "";
    bar.style.display = "flex";
    const start = host.coords(selection.from);
    const end = host.coords(selection.to);
    if (!start || !end) {
      bar.style.display = "none";
      return;
    }
    const height = bar.offsetHeight;
    const width = bar.offsetWidth;
    let top = start.top - height - 10;
    if (top < 100) top = end.bottom + 10; // no room above: show it below the selection
    const left = Math.min(Math.max(8, start.left - 12), window.innerWidth - width - 8);
    bar.style.top = `${top}px`;
    bar.style.left = `${left}px`;
  };

  host.subscribe(update);
  window.addEventListener("scroll", update, true);
  window.addEventListener("resize", update);

  return {
    setBusy(value) {
      busy = value;
      update();
    },
    // Greyed, not hidden, with the reason as the tooltip; {} when online again.
    setOffline(reasons) {
      offline = reasons || {};
      for (const [id, { button, title }] of Object.entries(buttons)) {
        const why = offline[id];
        button.classList.toggle("sc-soon", Boolean(why));
        if (why) button.setAttribute("aria-disabled", "true");
        else button.removeAttribute("aria-disabled");
        button.title = why || notes[id] || title;
      }
    },
    // Still clickable, with what the click will do as the tooltip; {} when set up.
    setNotes(given) {
      notes = given || {};
      for (const [id, { button, title }] of Object.entries(buttons)) {
        button.title = offline[id] || notes[id] || title;
      }
    },
    hide() {
      bar.style.display = "none";
    },
    destroy() {
      window.removeEventListener("scroll", update, true);
      window.removeEventListener("resize", update);
      bar.remove();
    },
  };
}
