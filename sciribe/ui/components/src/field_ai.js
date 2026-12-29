// The opening fields' AI actions (PLAN.md §2.4): Suggest title, Suggest abstract and
// Suggest keywords, one suggestion each, as a tracked change in the field (keywords: a
// tracked chip each, accepted or rejected on its own). While it is unresolved, the
// field's tag shows ↻ to ask again. They are active once the introduction is written;
// the introduction is found by the sections' roles, detected from their headings with
// the names in defaults/paper_words.yaml (the paper's language and English).

import { openingText, paperSections } from "./pending.js";
import { changeMark, countWords, fieldText } from "./words.js";
import { finishAiChange } from "./tracked_changes.js";

import { tx } from "./text.js";
export const ROLES = ["introduction", "related_work", "methods", "results", "discussion", "conclusion"];
const INTRO_MIN_WORDS = 100; // "the introduction is written" (PLAN.md §2.4)

// The fields' actions: the tag's button, ↻'s tooltip, and when it is offered (the
// field's state: empty, and for keywords the room the template's limit leaves).
const ACTIONS = {
  title: { key: "suggest_title", label: tx("editor.field_ai.suggest_title"), again: tx("editor.field_ai.suggest_another_title"), offered: () => true },
  abstract: { key: "suggest_abstract", label: tx("editor.field_ai.suggest_abstract"), again: tx("editor.field_ai.suggest_another_abstract"), offered: (f) => f.empty },
  keywords: { key: "suggest_keywords", label: tx("editor.field_ai.suggest_keywords"), again: tx("editor.field_ai.suggest_other_keywords"), offered: (f) => f.room !== 0 },
};

// The keyword chips: their text and pending change, if any.
function chips(node) {
  const out = [];
  node.forEach((child) => {
    if (child.type.name !== "keyword") return;
    const mark = child.marks.find((m) => m.type.name === "insertion" || m.type.name === "deletion");
    out.push({ text: child.attrs.text, changeId: mark?.attrs.changeId || null });
  });
  return out;
}

const NUMBERING = /^\s*(?:\d+(?:\.\d+)*|[ivxl]+)[.)]?\s+|^\s*第?\d+(?:\.\d+)*\s*[節章]\s*/u;
const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

// Each word of a name, with a short ending allowed ("related work" finds "Related
// Works", "relatert arbeid" finds "Relaterte arbeider"); ’ is read as '.
const apostrophes = (s) => s.replace(/[\u2019\u02bc]/g, "'");
const wordsOf = (name) => name.split(/\s+/).map((w) => `${escape(w)}\\p{L}{0,3}`).join("\\s+");

// The role a heading gives its section: the first role, in ROLES' order, one of whose
// names the heading contains as whole words, each with a short ending allowed
// ("Results and Discussion" is results, "Related Works" related work).
export function headingRole(heading, words) {
  for (const role of ROLES) if (hasName(heading, words[role])) return role;
  return "";
}

// Whether a heading holds one of `names` (the matching above).
export function hasName(heading, names) {
  const text = apostrophes(String(heading || "").toLowerCase().replace(NUMBERING, "").trim());
  if (!text) return false;
  return (names || []).some((name) => {
    const n = apostrophes(name.toLowerCase());
    return /[\p{Script=Latin}]/u.test(n) ? new RegExp(`(^|[^\\p{L}])${wordsOf(n)}($|[^\\p{L}])`, "u").test(text) : text.includes(n);
  });
}

// The role names for a document language: its own and English's.
export function roleNames(all, lang) {
  const code = String(lang || "en").split("-")[0].toLowerCase();
  const names = {};
  for (const c of new Set(["en", code])) {
    for (const [role, list] of Object.entries(all?.[c] || {})) names[role] = [...(names[role] || []), ...list];
  }
  return names;
}

// The paper's sections with their roles. Without an Introduction heading, the text
// before the first heading counts as the introduction (heading ""), or else the first
// top-level section without a role.
export function sectionsWithRoles(doc, names) {
  // A role chosen in the outline (step 11) wins over the detected one; "none" is none.
  // One literature review per paper (step 9): once a heading is chosen for it, the
  // others whose names match it are detected as none.
  const all = paperSections(doc);
  const held = all.some((s) => s.chosen === "related_work");
  const sections = all.map((s) => {
    let detected = headingRole(s.heading, names);
    if (held && detected === "related_work") detected = "";
    return { ...s, detected, role: s.chosen ? (s.chosen === "none" ? "" : s.chosen) : detected };
  });
  const top = Math.min(...sections.map((s) => s.level), Infinity);
  const opening = openingText(doc);
  if (opening) sections.unshift({ level: Number.isFinite(top) ? top : 1, heading: "", text: opening, role: "" });
  if (!sections.some((s) => s.role === "introduction")) {
    const first = opening ? sections[0] : sections.find((s) => s.level === top && !s.role && !s.chosen);
    if (first) first.role = "introduction";
  }
  return sections;
}

// Why the field's action can't run yet, or "" when it can.
function notReady(key, sections) {
  const top = Math.min(...sections.map((s) => s.level), Infinity);
  const intro = sections.find((s) => s.role === "introduction");
  const introOk = intro && countWords(intro.text) >= INTRO_MIN_WORDS;
  if (key === "abstract") {
    const other = sections.some((s) => s.level === top && s !== intro && countWords(s.text) > 0);
    return introOk && other ? "" : tx("editor.field_ai.write_the_introduction_and_at");
  }
  return introOk ? "" : tx("editor.field_ai.write_the_introduction_first");
}

function findField(doc, key) {
  let found = null;
  doc.forEach((node, pos) => {
    if (node.type.name === key) found = { node, pos };
  });
  return found;
}

// Which of the changes are still in the document (text or keyword chips).
function liveChanges(doc, ids) {
  const live = new Set();
  doc.descendants((node) => {
    if (!node.isText && node.type.name !== "keyword") return true;
    for (const id of ids) if (changeMark(node, "insertion", id) || changeMark(node, "deletion", id)) live.add(id);
    return false;
  });
  return ids.filter((id) => live.has(id));
}

// One per editor: the fields' unresolved suggestions ({ changeIds, previous }), the
// role names and what is offline. `onRun({ field, key })` starts an action.
export function createFieldAI(editor, { fields = {}, roleWords = {}, language = "en", onRun = () => {} } = {}) {
  const suggestions = {};
  let lang = language;
  let offline = {};
  let busy = "";
  const names = () => roleNames(roleWords, lang);

  // The field's suggestion while any of it is unresolved (for keywords, any chip).
  const active = (key) => {
    const s = suggestions[key];
    const live = s ? liveChanges(editor.state.doc, s.changeIds) : [];
    if (live.length) return { ...s, live };
    delete suggestions[key];
    return null;
  };

  // What decides whether the action is offered: an empty field; for keywords the room
  // left under the template's limit (null: no limit), not counting `own` suggestion.
  const fieldState = (key, node, own = []) => {
    const state = { empty: !fieldText(node), room: null };
    if (key === "keywords") {
      const max = fields.keywords?.maxItems;
      const kept = chips(node).filter((c) => !own.includes(c.changeId)).length;
      state.room = max ? Math.max(0, max - kept) : null;
    }
    return state;
  };
  const fullNote = () => {
    const k = fields.keywords || {};
    return tx("editor.field_ai.this_paper_has_the_most", { value: String(k.name || "keywords").toLowerCase(), max_items: k.maxItems });
  };

  return {
    // The paper's sections with their roles, for the outline (step 11).
    sections: () => sectionsWithRoles(editor.state.doc, names()),
    // The role names (the paper's language and English), for Literature review's button.
    names,
    setLanguage: (value) => (lang = value),
    setOffline: (reasons) => (offline = reasons || {}),
    // While another AI action runs: why the tags are greyed ("" when none runs).
    setBusy: (why) => (busy = why || ""),
    // What the field's tag shows: null for no button; otherwise its label, whether
    // it is ↻ (again), and why it is greyed ("" when it isn't).
    tagState(key) {
      const action = ACTIONS[key];
      const field = findField(editor.state.doc, key);
      if (!action || !field) return null;
      if (active(key)) return { label: "↻", title: action.again, again: true, why: busy || offline[action.key] || "" };
      const state = fieldState(key, field.node);
      if (!action.offered(state)) {
        if (key !== "keywords") return null;
        return { label: `✦ ${action.label}`, title: fullNote(), again: false, why: fullNote() };
      }
      const why = busy || offline[action.key] || notReady(key, sectionsWithRoles(editor.state.doc, names()));
      return { label: `✦ ${action.label}`, title: why || action.label, again: false, why };
    },
    run(key) {
      const action = ACTIONS[key];
      if (action) onRun({ kind: "suggest", field: key, key: action.key });
    },
    // What Python sends to the model, or { refused }: the field's text as it was
    // before the suggestion, the earlier suggestions (when asking again), the paper.
    data(key) {
      const action = ACTIONS[key];
      const field = findField(editor.state.doc, key);
      if (!action || !field) return { refused: tx("editor.field_ai.the_paper_has_no_field", { key }) };
      const current = active(key);
      const doc = editor.state.doc;
      const sections = sectionsWithRoles(doc, names());
      const state = fieldState(key, field.node, current?.live || []);
      if (!action.offered(state)) {
        if (key === "keywords") return { refused: fullNote() };
        return { refused: tx("editor.field_ai.fills_empty", { label: action.label, key }) };
      }
      const why = notReady(key, sections);
      if (why) return { refused: why };
      const title = findField(doc, "title");
      const abstract = findField(doc, "abstract");
      const outline = sections.filter((s) => s.heading).map((s) => ({ level: s.level, text: s.heading }));
      return {
        key: action.key,
        again: !!current,
        current:
          key === "keywords"
            ? chips(field.node).filter((c) => !(current?.live || []).includes(c.changeId)).map((c) => c.text).join("\n")
            : fieldText(field.node, current?.changeIds[0]),
        room: state.room,
        previous: current ? current.previous : [],
        context: {
          part: key,
          title: key === "title" || !title ? "" : fieldText(title.node),
          abstract: key === "abstract" || !abstract ? "" : fieldText(abstract.node),
          outline,
        },
        sections,
      };
    },
    // The model's suggestion as a tracked change: an earlier one is rejected first;
    // the title is replaced, the abstract filled, keyword chips added (`text`: a list).
    // True, or { refused }.
    apply(key, text, changeId, author) {
      if (key === "keywords") return applyKeywords(text, changeId, author);
      const value = String(text || "").trim();
      if (!value) return { refused: tx("editor.field_ai.the_model_gave_no_suggestion") };
      const before = active(key);
      if (before) editor.commands.rejectChange(before.changeIds[0]);
      const field = findField(editor.state.doc, key);
      if (!field) return { refused: tx("editor.field_ai.field_removed", { key }) };
      const { schema } = editor.state;
      const tr = editor.state.tr;
      const ins = schema.marks.insertion.create({ changeId, author });
      const start = field.pos + 1;
      const end = field.pos + field.node.nodeSize - 1;
      if (key === "title") {
        // The whole title is replaced: its words struck through, the new title after.
        const del = schema.marks.deletion.create({ changeId, author });
        field.node.forEach((child, offset) => {
          if (child.isText && !changeMark(child, "deletion")) tr.addMark(start + offset, start + offset + child.nodeSize, del);
        });
        tr.insert(end, schema.text(value, [ins]));
      } else {
        if (fieldText(field.node)) return { refused: tx("editor.field_ai.abstract_has_text") };
        // At the end of its last paragraph: after the label ("Abstract—"), if any.
        tr.insert(end - 1, schema.text(value, [ins]));
      }
      editor.view.dispatch(finishAiChange(editor, tr, [changeId]));
      suggestions[key] = { changeIds: [changeId], previous: [...(before?.previous || []), value] };
      return true;
    },
  };

  // Suggested keywords: the earlier suggestion's undecided chips go; the new terms,
  // less those the field has, up to the room left, are added as chips, each a tracked
  // insertion of its own (accepted or rejected one by one).
  function applyKeywords(terms, changeId, author) {
    const before = active("keywords");
    for (const id of before?.live || []) editor.commands.rejectChange(id);
    const field = findField(editor.state.doc, "keywords");
    if (!field) return { refused: tx("editor.field_ai.keywords_removed") };
    // Neither the field's keywords nor those suggested before (↻ brings new ones).
    const have = new Set([...chips(field.node).map((c) => c.text), ...(before?.previous || [])].map((t) => t.toLowerCase()));
    const room = fieldState("keywords", field.node).room;
    const fresh = [];
    for (const term of (terms || []).map((t) => String(t).trim()).filter(Boolean)) {
      if (have.has(term.toLowerCase())) continue;
      have.add(term.toLowerCase());
      fresh.push(term);
    }
    const added = room === null ? fresh : fresh.slice(0, room);
    const previous = [...(before?.previous || []), ...added];
    if (!added.length) {
      suggestions.keywords = { changeIds: [], previous };
      return { refused: tx("editor.field_ai.the_model_suggested_no_new") };
    }
    const { schema } = editor.state;
    const ids = added.map((_, i) => `${changeId}-${i + 1}`);
    const nodes = added.map((term, i) =>
      schema.nodes.keyword.create({ text: term }, null, [schema.marks.insertion.create({ changeId: ids[i], author })]),
    );
    const end = field.pos + field.node.nodeSize - 1;
    editor.view.dispatch(finishAiChange(editor, editor.state.tr.insert(end, nodes), ids));
    suggestions.keywords = { changeIds: ids, previous };
    return true;
  }
}
