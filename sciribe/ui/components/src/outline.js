// The outline pane (PLAN.md §2.4, step 11a): the paper's headings as a tree at the
// left of the editor, each with its words (its own text and its subsections'), a
// chevron to collapse its subsections and, for the top-level sections, its role in a
// drop-down like the editor's others (a detected role is shown lighter than a chosen
// one), or a role of the user's own (Custom…). Clicking a section
// goes to its heading, in the Word or the LaTeX view; the section holding the cursor
// is marked. The opening fields come first and the References section last, named
// as the template names them, without a role (their part is fixed).

import { Selection } from "@tiptap/pm/state";
import { iconElement } from "./icons.js";
import { fieldPlace, fieldsInLatex } from "./latex_fields.js";
import { countWords } from "./words.js";
import { chooseRole } from "./review_entry.js";

import { tx } from "./text.js";
const ROLE_LABELS = {
  introduction: tx("editor.outline.introduction"),
  related_work: tx("editor.outline.literature_review"),
  methods: tx("editor.outline.methods"),
  results: tx("editor.outline.results"),
  discussion: tx("editor.outline.discussion"),
  conclusion: tx("editor.outline.conclusion"),
};
const HEADING = /\\(section|subsection|subsubsection)\*?\s*[[{]/g;

// The LaTeX view's headings: where each starts, in the body, in order.
function latexHeadings(text) {
  const begin = text.indexOf("\\begin{document}");
  const out = [];
  for (const m of text.matchAll(HEADING)) if (m.index > begin) out.push(m.index);
  return out;
}

// A typed role name: a known role's key when it names one, else the name itself;
// null when empty.
function roleFor(text) {
  const name = text.replace(/\s+/g, " ").trim();
  if (!name) return null;
  const low = name.toLowerCase();
  if (low === "none" || low === "no role") return "none";
  for (const [key, label] of Object.entries(ROLE_LABELS)) {
    if (low === key || low === label.toLowerCase()) return key;
  }
  if (low === "related work") return "related_work"; // its name before step 9
  return name;
}

// The shortest custom role Ask can find (core/ai/refer.py, MIN_CUSTOM_ROLE): 3 Latin
// letters, or 2 characters in other scripts, where words are shorter (方法).
const shortest = (name) => (/[^\p{Script=Latin}\s\d\p{P}]/u.test(name) ? 2 : 3);
const tooShort = (name) => [...name].length < shortest(name);

// The opening fields and the References section, where they are in the Word view.
const FIELD_NAMES = { title: tx("editor.outline.title"), abstract: tx("editor.outline.abstract"), keywords: tx("editor.outline.keywords") };
function partsOf(doc, fields) {
  const out = [];
  doc.forEach((node, pos) => {
    const kind = node.type.name;
    if (kind === "authors") {
      const n = node.attrs.data?.authors?.length || 0;
      out.push({ kind, pos, end: pos + node.nodeSize, heading: n ? tx("editor.outline.authors", { n }) : tx("editor.outline.authors_2") });
    } else if (kind in FIELD_NAMES) {
      // The field's own text, without its label ("Abstract—").
      let text = "";
      node.descendants((child) => {
        if (child.isText && !child.marks.some((m) => m.type.name === "fieldLabel")) text += child.text;
        else if (child.type.name === "keyword") text += ` ${child.textContent} `;
        else if (child.isBlock && text) text += " ";
      });
      out.push({ kind, pos, end: pos + node.nodeSize, heading: fields[kind]?.name || FIELD_NAMES[kind], text: kind === "abstract" ? text : "", tip: text.trim() });
    } else if (kind === "references") {
      out.push({ kind, pos, end: Infinity, heading: node.textContent.trim() || tx("editor.outline.references") });
    }
  });
  return out;
}

// Where the References section starts in the LaTeX view: the piece holding
// \bibliography (its \renewcommand of the heading is in the same piece).
function latexReferences(text) {
  const at = text.lastIndexOf("\\bibliography{");
  if (at < 0) return undefined;
  const gap = text.lastIndexOf("\n\n", at);
  return gap < 0 ? at : gap + 2;
}

const isCustom = (role) => Boolean(role) && role !== "none" && !(role in ROLE_LABELS);

export function createOutline(box, { editor, sections, fields = {}, latexView, latexShown, scroller }) {
  const collapsed = new Set();
  let timer = null;
  let list = [];
  let stale = false; // changed while the pane was minimized: drawn when it is shown
  let editing = false; // a custom role is being typed: not redrawn meanwhile
  let pinned = null; // the authors card went to: marked while the cursor stays put

  // The role drop-down's list: one menu at a time, like the editor's other menus.
  const menu = document.createElement("div");
  menu.className = "sc-context-menu sc-outline-menu";
  menu.setAttribute("role", "menu");
  document.body.appendChild(menu);
  let menuFor = null;
  const closeMenu = () => {
    menu.style.display = "none";
    menu.replaceChildren();
    menuFor?.setAttribute("aria-expanded", "false");
    menuFor = null;
  };
  document.addEventListener("mousedown", (e) => {
    if (menuFor && !menu.contains(e.target) && !menuFor.contains(e.target)) closeMenu();
  }, true);
  document.addEventListener("keydown", (e) => {
    if (menuFor && e.key === "Escape") closeMenu();
  }, true);

  // Which section holds the cursor: its index in `list`, or -1.
  function current() {
    if (latexShown()) {
      const view = latexView();
      if (!view) return -1;
      const at = view.state.selection.main.head;
      return holding(latexSpans(view.state.doc.toString()), at);
    }
    const at = editor.state.selection.from;
    if (pinned && pinned.at === at && list[pinned.index]?.kind === "authors") return pinned.index;
    pinned = null;
    return holding(list.map((s) => ({ from: s.pos, to: s.end })), at);
  }

  // The entry holding `at`: a section runs on to the next one; a field holds only
  // its own text, so the text before the first heading marks none.
  function holding(spans, at) {
    let k = -1;
    spans.forEach((s, i) => {
      if (s && s.from <= at && at <= s.to) k = i;
    });
    return k;
  }

  // Where each entry is in the LaTeX view's text (null: not there).
  function latexSpans(text) {
    const present = fieldsInLatex(text, fields)?.present || {};
    return latexStarts(text).map((from, i) => {
      if (from === undefined) return null;
      const kind = list[i].kind;
      return { from, to: kind && kind !== "references" ? present[kind].to : Infinity };
    });
  }

  // Where each entry of `list` starts in the LaTeX view's text (undefined: not there).
  function latexStarts(text) {
    const headings = latexHeadings(text);
    const present = fieldsInLatex(text, fields)?.present || {};
    let k = 0;
    return list.map((s) => {
      if (!s.kind) return headings[k++];
      if (s.kind === "references") return latexReferences(text);
      return present[s.kind]?.from;
    });
  }

  function go(index) {
    const section = list[index];
    if (!section) return;
    if (latexShown()) {
      const view = latexView();
      const text = view.state.doc.toString();
      // A field not written yet: where its "+ Field" button is.
      const start = latexStarts(text)[index] ?? (section.kind && section.kind !== "references" ? fieldPlace(text, fields, section.kind) : null);
      if (start === undefined || start === null) return;
      const line = view.state.doc.lineAt(start);
      view.dispatch({ selection: { anchor: line.from }, effects: view.constructor.scrollIntoView(line.from, { y: "start", yMargin: 24 }) });
      view.focus();
      return;
    }
    const { state } = editor;
    // Into the heading or field (the authors are a card: the cursor goes after it).
    const into = section.kind === "authors" ? section.pos + state.doc.nodeAt(section.pos).nodeSize : section.pos + 1;
    const tr = state.tr.setSelection(Selection.near(state.doc.resolve(into)));
    editor.view.dispatch(tr);
    // The authors card holds no cursor (it goes into the field after it): the card
    // stays marked until the cursor moves.
    pinned = section.kind === "authors" ? { index, at: tr.selection.from } : null;
    editor.view.focus();
    const dom = editor.view.nodeDOM(section.pos);
    const pane = scroller();
    if (dom && pane) pane.scrollTo({ top: pane.scrollTop + dom.getBoundingClientRect().top - pane.getBoundingClientRect().top - 24, behavior: "smooth" });
    render();
  }

  // A choice, not an edit to review; the Literature review role has one holder.
  const setRole = (section, role) => chooseRole(editor, section.pos, role || null);

  function roleMenu(section) {
    const auto = section.chosen ? section.detected : section.role;
    const label = (value) =>
      value === "" ? tx("editor.outline.detected", { role: ROLE_LABELS[auto] || tx("editor.outline.no_role") }) : value === "none" ? tx("editor.outline.no_role") : ROLE_LABELS[value] || value;
    const chosen = section.chosen || "";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "sc-dropdown sc-outline-role" + (chosen ? "" : " auto");
    button.title = chosen ? tx("editor.outline.section_role_chosen") : tx("editor.outline.section_role_detected_from_the");
    button.setAttribute("aria-haspopup", "menu");
    button.setAttribute("aria-expanded", "false");
    const text = document.createElement("span");
    text.className = "sc-dropdown-text";
    text.textContent = label(chosen);
    const chevron = iconElement("chevron_down", 14);
    chevron.classList.add("sc-dropdown-chevron");
    button.append(text, chevron);
    button.addEventListener("click", () => {
      if (menuFor === button) return closeMenu();
      closeMenu();
      // The paper's custom roles are offered to every section.
      const custom = [...new Set(list.map((s) => s.chosen).filter(isCustom))];
      const item = (text, checked, run) => {
        const item = document.createElement("button");
        item.type = "button";
        item.className = "sc-cm-item";
        item.setAttribute("role", "menuitemradio");
        item.setAttribute("aria-checked", String(checked));
        const mark = checked ? iconElement("checkmark", 16) : document.createElement("span");
        mark.classList.add("sc-cm-icon");
        const name = document.createElement("span");
        name.textContent = text;
        item.append(mark, name);
        item.addEventListener("mouseenter", () => {
          for (const other of menu.querySelectorAll(".sc-cm-active")) other.classList.remove("sc-cm-active");
          item.classList.add("sc-cm-active");
        });
        item.addEventListener("click", () => {
          closeMenu();
          run();
        });
        menu.append(item);
      };
      for (const value of ["", ...Object.keys(ROLE_LABELS), ...custom, "none"]) {
        item(label(value), value === chosen, () => value !== chosen && setRole(section, value));
      }
      menu.append(Object.assign(document.createElement("div"), { className: "sc-cm-sep" }));
      item(tx("editor.outline.custom"), false, () => typeRole(section, button, isCustom(chosen) ? chosen : ""));
      const r = button.getBoundingClientRect();
      menu.style.display = "block";
      menu.style.left = `${r.left}px`;
      menu.style.top = `${Math.min(r.bottom + 4, window.innerHeight - menu.offsetHeight - 8)}px`;
      menuFor = button;
      button.setAttribute("aria-expanded", "true");
    });
    return button;
  }

  // A role of the user's own: the drop-down becomes a text box; Enter or leaving it
  // keeps the name, Escape cancels. A known role's name picks that role.
  function typeRole(section, button, value) {
    const input = document.createElement("input");
    input.className = "sc-dropdown sc-outline-role sc-outline-custom";
    input.placeholder = tx("editor.outline.role_name");
    input.maxLength = 40;
    input.value = value;
    input.setAttribute("aria-label", tx("editor.outline.custom_section_role"));
    const hint = document.createElement("div");
    hint.className = "sc-outline-hint";
    let done = false;
    const finish = (keep) => {
      if (done) return;
      const name = input.value.replace(/\s+/g, " ").trim();
      if (keep && name && tooShort(name) && roleFor(name) === name) {
        if (keep === "enter") {
          // Too short to be found when Ask names it: say so and stay.
          input.classList.add("invalid");
          hint.textContent = shortest(name) === 3 ? tx("editor.outline.at_least_3_letters") : tx("editor.outline.at_least_2_characters");
          input.after(hint);
          return;
        }
        keep = false; // leaving it: as Escape
      }
      done = true;
      editing = false;
      const role = keep ? roleFor(input.value) : null;
      if (role !== null && role !== (section.chosen || "")) setRole(section, role);
      else render();
    };
    input.addEventListener("keydown", (e) => {
      e.stopPropagation();
      if (e.key === "Enter") finish("enter");
      if (e.key === "Escape") finish(false);
    });
    input.addEventListener("blur", () => finish(true));
    input.addEventListener("input", () => {
      input.classList.remove("invalid");
      hint.remove();
    });
    editing = true;
    button.replaceWith(input);
    input.focus();
    input.select(); // typing replaces the name shown
  }

  function render() {
    if (editing) return;
    if (box.offsetParent === null) {
      stale = true; // minimized: drawn when shown
      return;
    }
    stale = false;
    closeMenu();
    const headings = sections().filter((s) => s.heading && s.id !== undefined);
    const minLevel = Math.min(...headings.map((s) => s.level), Infinity);
    const top = Number.isFinite(minLevel) ? minLevel : 1;
    const parts = partsOf(editor.state.doc, fields).map((p) => ({ ...p, level: top }));
    list = [...parts, ...headings.map((s) => ({ ...s, end: Infinity }))].sort((a, b) => a.pos - b.pos);
    const here = current();
    box.replaceChildren();
    const empty = document.createElement("div");
    empty.className = "sc-outline-empty";
    empty.textContent = tx("editor.outline.headings_appear_here");
    let hiddenBelow = Infinity; // inside a collapsed section: deeper levels are hidden
    list.forEach((s, i) => {
      if (s.level > hiddenBelow) return;
      hiddenBelow = Infinity;
      const hasChildren = !s.kind && i + 1 < list.length && list[i + 1].level > s.level;
      const row = document.createElement("div");
      row.className = "sc-outline-item" + (i === here ? " current" : "");
      row.style.paddingLeft = `${8 + (s.level - top) * 14}px`;
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "sc-outline-toggle";
      if (hasChildren) {
        const closed = collapsed.has(s.id);
        toggle.append(iconElement(closed ? "chevron_right" : "chevron_down", 14));
        toggle.title = closed ? tx("editor.outline.show_subsections") : tx("editor.outline.hide_subsections");
        toggle.addEventListener("click", () => {
          if (closed) collapsed.delete(s.id);
          else collapsed.add(s.id);
          render();
        });
        if (closed) hiddenBelow = s.level;
      } else toggle.disabled = true;
      const name = document.createElement("button");
      name.type = "button";
      name.className = "sc-outline-name";
      name.textContent = s.heading;
      name.title = s.tip || s.heading;
      name.addEventListener("click", () => go(i));
      const line = document.createElement("div");
      line.className = "sc-outline-line";
      line.append(toggle, name);
      // Words: a section's (subsections included) and the abstract's.
      if (!s.kind || s.kind === "abstract") {
        const words = document.createElement("span");
        words.className = "sc-outline-words";
        const n = countWords(s.text);
        words.textContent = String(n);
        words.title = s.kind ? `${n} words` : tx("editor.outline.words_subsections_included", { n });
        line.append(words);
      }
      row.append(line);
      if (s.kind) row.classList.add("sc-outline-part");
      else if (s.level === top) row.append(roleMenu(s));
      if (s.kind === "references" && !headings.length) box.append(empty);
      box.append(row);
    });
    if (!headings.length && !list.some((s) => s.kind === "references")) box.append(empty);
  }

  const later = () => {
    clearTimeout(timer);
    timer = setTimeout(render, 150);
  };
  editor.on("update", later);
  editor.on("selectionUpdate", later);
  render();
  return { render: later, shown: () => stale && render() };
}
