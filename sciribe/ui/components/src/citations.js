// Citations drawn in the paper's style (PLAN.md §3, step 1b): each \cite piece in the
// Word view shows as a chip, "[1]" or "(Smith et al., 2021)", drawn by citeproc-js
// (CPAL-1.0, used unmodified) from the paper's references (CSL-JSON) and the
// template's CSL style. Numbers follow the order of first citation, as in the PDF.
import CSL from "citeproc";

// \cite{a,b}, \cite[p.~5]{a}, \citep[see][ch.~2]{a}, \citet{a}, \textcite{a}…
const CITE = /^\\([A-Za-z]*cite[A-Za-z]*)\*?\s*((?:\[[^\]]*\]\s*){0,2})\{([^}]*)\}$/;

const IN_TEXT = new Set(["citet", "textcite", "Textcite", "Citet"]); // Smith et al. [1]
const AUTHOR = new Set(["citeauthor", "Citeauthor"]);
const YEAR = new Set(["citeyear", "citeyearpar"]);

const LABELS = [
  [/^(?:p|pp|page|pages)\.?$/i, "page"],
  [/^(?:ch|chap|chapter)\.?$/i, "chapter"],
  [/^(?:sec|section|§)\.?$/i, "section"],
  [/^(?:fig|figure)\.?$/i, "figure"],
  [/^(?:vol|volume)\.?$/i, "volume"],
  [/^(?:eq|equation)\.?$/i, "equation"],
  [/^(?:para|paragraph|¶)\.?$/i, "paragraph"],
  [/^(?:l|line|lines|ll)\.?$/i, "line"],
];

// LaTeX in a prenote or postnote as plain text: ~ a space, -- a dash, braces dropped.
const plain = (tex) =>
  tex
    .replace(/\\[,;: ]|~/g, " ")
    .replace(/---/g, "—")
    .replace(/--/g, "–")
    .replace(/\\([&%$#_])/g, "$1")
    .replace(/[{}]/g, "")
    .replace(/\s+/g, " ")
    .trim();

// A postnote as a CSL locator: "p.~5" → page 5, "12" → page 12, else a suffix.
function locator(note) {
  const text = plain(note);
  if (!text) return {};
  if (/^[0-9ivxlc]+(?:\s*[–-]\s*[0-9ivxlc]+)?$/i.test(text)) return { locator: text, label: "page" };
  const m = text.match(/^(\S+?\.?)\s+(.+)$/);
  if (m) {
    for (const [re, label] of LABELS) if (re.test(m[1])) return { locator: m[2], label };
  }
  return { suffix: `, ${text}` };
}

/** A \cite piece's parts, or null when the source isn't a citation (\nocite included). */
export function parseCite(source) {
  const m = CITE.exec((source || "").trim());
  if (!m || m[1] === "nocite") return null;
  const notes = [...m[2].matchAll(/\[([^\]]*)\]/g)].map((n) => n[1]);
  const [pre, post] = notes.length === 2 ? notes : ["", notes[0] || ""];
  const keys = m[3]
    .split(",")
    .map((k) => k.trim())
    .filter(Boolean);
  return { command: m[1], keys, prefix: plain(pre), ...locator(post) };
}

export function createCitations() {
  let style = { key: "", xml: "", locale: "", lang: "en-US", superscript: false };
  let items = new Map(); // id → CSL-JSON item
  let gone = new Map(); // id → CSL-JSON item: removed with Undo still able to bring it back
  let engine = null;
  let shown = { signature: null, texts: [] };
  let list = []; // the citations last drawn, with their parsed keys
  let listed = { signature: null, entries: [] };

  const sys = {
    retrieveLocale: () => style.locale,
    retrieveItem: (id) => items.get(id),
  };

  function makeEngine() {
    if (!style.xml) return null;
    try {
      engine = new CSL.Engine(sys, style.xml, style.lang || "en-US", true);
      engine.setOutputFormat("text");
    } catch (error) {
      console.warn("Sciribe: the citation style could not be loaded", error);
      engine = null;
    }
    return engine;
  }

  // The citeproc citation for one piece: its known keys, with the page and notes.
  function citation(parsed, n) {
    const known = parsed.keys.filter((k) => items.has(k));
    const citationItems = known.map((id, i) => {
      const item = { id };
      if (i === 0 && parsed.prefix) item.prefix = `${parsed.prefix} `;
      if (i === known.length - 1) {
        if (parsed.locator) Object.assign(item, { locator: parsed.locator, label: parsed.label });
        if (parsed.suffix) item.suffix = parsed.suffix;
      }
      // \citet and \citeyear: the citation without the names (the names written
      // before it, below), "Lee (2020)" in author-date styles, "Lee [4]" in numeric.
      if (IN_TEXT.has(parsed.command) || YEAR.has(parsed.command)) item["suppress-author"] = true;
      return item;
    });
    return { citationID: `c${n}`, citationItems, properties: { noteIndex: 0 } };
  }

  // The names written in the text for \citet and \citeauthor: Lee; Smith and Müller;
  // Zheng et al. (not every style has a form for them, IEEE has none).
  const names = (parsed) =>
    parsed.keys
      .filter((k) => items.has(k))
      .map((k) => shortNames(items.get(k)))
      .join("; ");

  // The chip text for each citation, in order: the missing keys shown as [?].
  function draw(list) {
    const texts = list.map(() => "");
    const counted = [];
    list.forEach((c, i) => {
      if (c.parsed.keys.some((k) => items.has(k))) counted.push(i);
    });
    if (counted.length && (engine || makeEngine())) {
      try {
        const live = counted.filter((i) => !list[i].deleted);
        const built = live.map((i) => citation(list[i].parsed, i));
        const result = engine.rebuildProcessorState(built, "text");
        result.forEach(([id, , text], j) => {
          texts[live[j]] = text;
        });
        for (const i of counted) {
          const { command } = list[i].parsed;
          if (AUTHOR.has(command)) texts[i] = names(list[i].parsed);
          else if (IN_TEXT.has(command)) texts[i] = `${names(list[i].parsed)} ${texts[i]}`;
        }
        // A citation pending deletion is drawn as it was, without taking a number:
        // by the engine when its papers are cited elsewhere too (they have numbers),
        // otherwise as "Lee, 2020" (asking the engine about a paper it hasn't
        // numbered upsets its reference list).
        const numbered = new Set(live.flatMap((i) => list[i].parsed.keys));
        for (const i of counted) {
          if (!list[i].deleted) continue;
          const known = list[i].parsed.keys.filter((k) => items.has(k));
          if (!known.every((k) => numbered.has(k))) {
            texts[i] = known.map((k) => [shortNames(items.get(k)), yearOf(items.get(k))].filter(Boolean).join(", ")).join("; ");
            continue;
          }
          const c = citation(list[i].parsed, i);
          const drawn = engine.makeCitationCluster(c.citationItems);
          const { command } = list[i].parsed;
          texts[i] = AUTHOR.has(command) ? names(list[i].parsed) : IN_TEXT.has(command) ? `${names(list[i].parsed)} ${drawn}` : drawn;
        }
      } catch (error) {
        console.warn("Sciribe: a citation could not be drawn", error);
      }
    }
    const nameYear = (item) => [shortNames(item), yearOf(item)].filter(Boolean).join(", ");
    return texts.map((text, i) => {
      const { keys } = list[i].parsed;
      // A struck citation of a removed reference: drawn with its names, not as [?].
      const struck = list[i].deleted ? keys.filter((k) => !items.has(k) && gone.has(k)) : [];
      if (struck.length) text = [text, ...struck.map((k) => nameYear(gone.get(k)))].filter(Boolean).join("; ");
      const missing = keys.filter((k) => !items.has(k) && !struck.includes(k));
      if (!missing.length) return { text: text || "[?]", missing };
      return { text: text ? `${text}${text.startsWith("[") ? "," : ""} [?]` : "[?]", missing };
    });
  }

  return {
    /** The paper's style and references; redrawn at the next refresh when changed. */
    set({ key = "", xml = "", locale = "", lang = "en-US", superscript = false, references = [] } = {}) {
      if (key !== style.key || xml !== style.xml || locale !== style.locale || lang !== style.lang) {
        style = { key, xml, locale, lang, superscript: !!superscript };
        engine = null;
      }
      const next = new Map(references.map((r) => [r.id, r]));
      if (JSON.stringify([...next]) !== JSON.stringify([...items])) {
        items = next;
        engine = null; // citeproc keeps items it has seen
      }
      shown.signature = null;
      listed.signature = null;
    },
    /** Whether the style's citations are raised numbers (Nature, AMA…; step 6a). */
    superscript: () => style.superscript,
    /** The removed references Undo can still bring back (ref_log.js). */
    setGone(next) {
      const ids = (map) => JSON.stringify([...map.keys()]);
      if (ids(next) === ids(gone)) return;
      gone = next;
      shown.signature = null;
    },
    /** Whether the paper cites at least one of its references (PLAN.md §3, step 2). */
    citesAny: (sources) => sources.some((s) => parseCite(s)?.keys.some((k) => items.has(k))),
    /**
     * The References list for the citations last drawn (call texts() first): each
     * cited paper's entry in the style, as HTML, in the style's order; "inserted" when
     * all its citations are pending insertions, and, after them, "deleted" (struck,
     * without a number) when its only citations are pending deletions.
     */
    entries(inserted) {
      const signature = JSON.stringify([shown.signature, inserted]);
      if (signature === listed.signature) return listed.entries;
      const live = new Map(); // id → every live citation of it is a pending insertion
      const gone = new Set();
      list.forEach((c, i) => {
        for (const k of c.parsed?.keys || []) {
          if (!items.has(k)) continue;
          if (c.deleted) gone.add(k);
          else live.set(k, (live.get(k) ?? true) && !!inserted[i]);
        }
      });
      const out = [];
      if (engine && live.size) {
        try {
          engine.setOutputFormat("html");
          const made = engine.makeBibliography();
          if (made) {
            const [params, html] = made;
            params.entry_ids.forEach((ids, n) => {
              const id = String(ids[0] ?? ids);
              out.push({ id, html: html[n], state: live.get(id) ? "inserted" : "" });
            });
          }
        } catch (error) {
          console.warn("Sciribe: the reference list could not be drawn", error);
        } finally {
          engine.setOutputFormat("text");
        }
      }
      const struck = [...gone].filter((k) => !live.has(k));
      if (struck.length && style.xml) {
        try {
          const other = new CSL.Engine(sys, style.xml, style.lang || "en-US", true);
          other.setOutputFormat("html");
          other.updateItems(struck);
          const made = other.makeBibliography();
          if (made) {
            const [params, html] = made;
            params.entry_ids.forEach((ids, n) => {
              const id = String(ids[0] ?? ids);
              out.push({ id, html: html[n].replace(/<div class="csl-left-margin">.*?<\/div>/, ""), state: "deleted" });
            });
          }
        } catch (error) {
          console.warn("Sciribe: a struck reference could not be drawn", error);
        }
      }
      listed = { signature, entries: out };
      return out;
    },
    /**
     * For the PDF in a style other than the template's (step 6a-2): each LaTeX
     * citation in `sources`, in the paper's order, as HTML (italics, superscript…)
     * from a fresh engine, so the chips are left as they are; and the reference list
     * for them: [{ id, label, html }]. A key the paper lacks is "[?]"; null for text
     * that is not a citation.
     */
    forPrint(sources) {
      const parsed = sources.map((source) => parseCite(source));
      const out = { texts: parsed.map((p) => (p ? "[?]" : null)), entries: [] };
      if (!style.xml) return out;
      const escapeHtml = (t) => String(t).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]);
      const nameText = (p) => escapeHtml(p.keys.filter((k) => items.has(k)).map((k) => shortNames(items.get(k))).join("; "));
      let print;
      try {
        print = new CSL.Engine(sys, style.xml, style.lang || "en-US", true);
        print.setOutputFormat("html");
        const counted = parsed.map((p, i) => (p && p.keys.some((k) => items.has(k)) ? i : -1)).filter((i) => i >= 0);
        const built = counted.map((i) => citation(parsed[i], i));
        const result = built.length ? print.rebuildProcessorState(built, "html") : [];
        result.forEach(([, , html], j) => {
          const i = counted[j];
          const { command } = parsed[i];
          let text = html;
          if (AUTHOR.has(command)) text = nameText(parsed[i]);
          else if (IN_TEXT.has(command)) text = `${nameText(parsed[i])} ${html}`;
          const missing = parsed[i].keys.some((k) => !items.has(k));
          out.texts[i] = missing ? `${text}${text.startsWith("[") ? "," : ""} [?]` : text;
        });
        if (built.length) {
          const made = print.makeBibliography();
          if (made) {
            const [params, html] = made;
            params.entry_ids.forEach((ids, n) => {
              const entry = html[n];
              const label = entry.match(/<div class="csl-left-margin">([\s\S]*?)<\/div>/);
              const body = entry.match(/<div class="csl-right-inline">([\s\S]*?)<\/div>/);
              out.entries.push({
                id: String(ids[0] ?? ids),
                label: label ? label[1].trim() : "",
                html: (body ? body[1] : entry.replace(/^\s*<div class="csl-entry">|<\/div>\s*$/g, "")).trim(),
              });
            });
            out.hanging = !!params.hangingindent;
          }
        }
      } catch (error) {
        console.warn("Sciribe: the citations could not be drawn for the PDF", error);
      }
      return out;
    },
    item: (id) => items.get(id),
    /** Chip texts for the citations [{source, deleted}], in the paper's order. */
    texts(citationList) {
      const signature = JSON.stringify(citationList.map((c) => [c.source, c.deleted]));
      if (signature === shown.signature) return shown.texts;
      list = citationList.map((c) => ({ ...c, parsed: parseCite(c.source) }));
      shown = { signature, texts: draw(list) };
      return shown.texts;
    },
  };
}

function familyNames(item) {
  return (item.author || item.editor || []).map((p) =>
    [p["non-dropping-particle"], p.family || p.literal || ""].filter(Boolean).join(" "),
  );
}

const yearOf = (item) => item?.issued?.["date-parts"]?.[0]?.[0] ?? "";

/** Lee; Smith and Müller; Zheng et al. */
export function shortNames(item) {
  const people = familyNames(item);
  if (people.length > 2) return `${people[0]} et al.`;
  return people.join(" and ") || item.title || "";
}

// "Nofer, Gomber, Hinz & Schiereck (2017). Blockchain." for a chip's tooltip.
export function describe(item) {
  if (!item) return "";
  const people = (item.author || item.editor || []).map((p) => p.family || p.literal || "");
  // Short, as Sciribe's own lists are (PLAN.md §3): two names, else "Smith et al.".
  const who = people.length > 2 ? `${people[0]} et al.` : people.join(" & ");
  const year = item.issued?.["date-parts"]?.[0]?.[0];
  return [who, year ? `(${year})` : "", item.title ? `${item.title}.` : ""].filter(Boolean).join(" ");
}
