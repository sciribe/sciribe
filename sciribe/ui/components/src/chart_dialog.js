// The chart dialog (PLAN.md §12, Phase 5 step 6a-1): Insert → Chart from data. A grid
// of the data, typed or pasted (from Excel, Sheets or CSV text), the chart type, the
// column on the x axis and the columns drawn, the axis labels and the legend, and a
// live preview drawn by Sciribe (charts.py) in the paper's font and column width. The
// cells drawn that aren't clean numbers are marked, not fixed: text is left out until
// edited, clear cases (12%, 1,5) read and marked to check, empty cells are gaps.
// A CSV or Excel file can be imported (step 6a-2): read by Sciribe (chart_import.py),
// what can't be told from the file asked above the grid, the choices shown to change.

import { windowId } from "./figure.js";
import { iconElement } from "./icons.js";
import { showMenu } from "./statements.js";

import { tx } from "./text.js";
const KINDS = [
  ["bar", tx("editor.chart_dialog.bar")],
  ["line", tx("editor.chart_dialog.line")],
  ["scatter", tx("editor.chart_dialog.scatter")],
  ["gantt", tx("editor.chart_dialog.gantt")],
];
// Gantt charts: the columns' roles, and words in a header that tell a done column.
const ROLES = [
  ["x", "Task"],
  ["start", "Start"],
  ["end", "End"],
  ["group", "Group"],
  ["done", "Done %"],
];
const DONE_HEADER = /%|done|progress|complet|fertig|erledigt|fait|avanc|ferdig|utført|完了|進捗/i;
const TIME = /^(\d{4}-\d{1,2}(-\d{1,2}([T ][\d:.]+)?)?|\d{4}\/\d{1,2}|\d{1,2}[./-]\d{1,2}[./-](\d{2}|\d{4})|[dwmq]\s*\d+(\.\d+)?)$/i;
const SEPARATORS = { ",": tx("editor.chart_dialog.comma"), ";": tx("editor.chart_dialog.semicolon"), "\t": tx("editor.chart_dialog.tab"), "|": tx("editor.chart_dialog.vertical_bar") };
const DECIMALS = { ".": tx("editor.chart_dialog.point_1_5"), ",": tx("editor.chart_dialog.comma_1_5") };
const HINT = tx("editor.chart_dialog.type_the_data_paste_it");
// What a marked cell's tip says (gantt: of a Gantt chart's times).
const TITLES = {
  text: (gantt) => (gantt ? tx("editor.chart_dialog.not_a_time_sciribe_reads") : tx("editor.chart_dialog.not_a_number_left_out")),
  log: () => tx("editor.chart_dialog.not_drawn_on_a_log"),
  read: (gantt) => (gantt ? tx("editor.chart_dialog.day_and_month_could_be") : tx("editor.chart_dialog.read_as_a_number_check")),
  order: () => tx("editor.chart_dialog.ends_before_it_starts_not"),
};
const NUMBER = /^[-+\u2212]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/;
const isNumber = (text) => NUMBER.test(text.trim());

const element = (tag, className, text) => {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
};

// Pasted text as rows of cells: tab-separated (Excel, Sheets), else CSV with commas
// or semicolons when every line splits into the same number of cells (step 6a-2 asks
// when unsure; here a single column otherwise). Quoted cells kept whole.
export function pastedRows(text) {
  const lines = text.replace(/\r\n?/g, "\n").replace(/\n+$/, "").split("\n");
  const split = (line, sep) => {
    const out = [];
    let cell = "";
    let quoted = false;
    for (let i = 0; i < line.length; i++) {
      const ch = line[i];
      if (quoted) {
        if (ch === '"' && line[i + 1] === '"') (cell += '"'), i++;
        else if (ch === '"') quoted = false;
        else cell += ch;
      } else if (ch === '"' && !cell.trim()) quoted = true;
      else if (ch === sep) out.push(cell), (cell = "");
      else cell += ch;
    }
    out.push(cell);
    return out.map((c) => c.trim());
  };
  if (text.includes("\t")) return lines.map((l) => split(l, "\t"));
  for (const sep of [";", ","]) {
    const counts = lines.map((l) => split(l, sep).length);
    if (counts[0] > 1 && counts.every((n) => n === counts[0])) return lines.map((l) => split(l, sep));
  }
  return lines.map((l) => [l.trim()]);
}

/** Opens the dialog; `onInsert(asset)` puts the chart's figure in the paper. With
 * `chart` (its saved data and settings, step 6b-1) it edits that chart: *Update*. */
export function openChartDialog({ onInsert, onClose, chart = null }) {
  const state = {
    kind: "bar",
    columns: ["", ""],
    rows: Array.from({ length: 5 }, () => ["", ""]),
    x: 0,
    series: [1],
    xLabel: null, // null: the x column's name, until typed
    yLabel: null, // null: the one series' name, until typed
    legend: true,
    seriesChosen: false, // the drawn columns chosen by hand: not guessed again
    // More options (step 6c-1); a new chart gets the colour-blind palette.
    logX: false,
    logY: false,
    stacked: false,
    palette: "colour",
    errors: {}, // step 6c-2: a drawn series' column -> its ± column (not drawn)
    // A Gantt chart: the task's name in column x; -1: no such column.
    start: -1,
    end: -1,
    group: -1,
    done: -1,
    groupStyle: "legend",
    dayFirst: null, // 3/1/2026: null, as the data or the paper's language tells
    unit: "months", // plain numbers as times
    wide: true, // across the page in a two-column paper
    ganttChosen: false, // the roles chosen by hand: not guessed again
  };
  let reading = null; // how the preview read the times (gantt.py Reading)
  let twoColumns = false;
  if (chart) {
    const width = Math.max(2, chart.columns?.length || 0);
    state.columns = Array.from({ length: width }, (_, c) => chart.columns?.[c] ?? "");
    state.rows = (chart.rows?.length ? chart.rows : [[]]).map((r) => Array.from({ length: width }, (_, c) => r[c] ?? ""));
    Object.assign(state, { kind: chart.kind || "bar", x: chart.x ?? 0, series: [...(chart.series || [])], legend: chart.legend ?? true, seriesChosen: true });
    // A chart made before 6c keeps matplotlib's colours ("default") until one is chosen.
    Object.assign(state, { logX: !!chart.log_x, logY: !!chart.log_y, stacked: !!chart.stacked, palette: chart.palette || "default" });
    state.errors = Object.fromEntries(Object.entries(chart.errors || {}).map(([s, e]) => [Number(s), Number(e)]));
    Object.assign(state, { start: chart.start ?? -1, end: chart.end ?? -1, group: chart.group ?? -1, done: chart.done ?? -1 });
    Object.assign(state, { groupStyle: chart.group_style || "legend", dayFirst: chart.day_first ?? null, unit: chart.unit || "months", wide: chart.wide ?? true, ganttChosen: true });
  }
  const verb = chart ? tx("editor.chart_dialog.update") : tx("common.insert");
  let notes = [];
  let timer = 0;
  let asked = 0;

  const backdrop = element("div", "sc-chart-backdrop");
  const card = element("div", "sc-chart-dialog");
  card.setAttribute("role", "dialog");
  card.setAttribute("aria-label", chart ? tx("editor.chart_dialog.edit_chart") : tx("editor.chart_dialog.chart_from_data"));
  backdrop.append(card);

  const title = element("h2", "sc-chart-title", chart ? tx("editor.chart_dialog.edit_chart") : tx("editor.chart_dialog.chart_from_data"));
  const hint = element("div", "sc-chart-hint", HINT);
  const gridBox = element("div", "sc-chart-gridbox");
  const grid = element("table", "sc-chart-grid");
  gridBox.append(grid);
  const gridButtons = element("div", "sc-chart-gridbuttons");
  const button = (label, cls, handler) => {
    const b = element("button", cls, label);
    b.type = "button";
    b.addEventListener("click", handler);
    return b;
  };
  let focus = { row: 0, col: 0 }; // the cell last focused (-1: the header row)
  // Importing a file: kept to read again when a choice is changed.
  const fileInput = element("input");
  fileInput.type = "file";
  fileInput.accept = ".csv,.tsv,.txt,.xlsx,.xlsm";
  fileInput.style.display = "none";
  let imported = null; // {file, choices: those picked by hand, reply}
  const importLine = element("div", "sc-chart-importline");
  const question = element("div", "sc-chart-question");
  importLine.style.display = "none";
  question.style.display = "none";
  const importButton = button(tx("editor.chart_dialog.import_file"), "btn sc-chart-small sc-chart-import", () => fileInput.click());
  fileInput.addEventListener("change", () => {
    const file = fileInput.files?.[0];
    fileInput.value = "";
    if (file) readFile(file, {});
  });
  gridButtons.append(
    importButton,
    fileInput,
    button("+ Row", "btn sc-chart-small", () => {
      state.rows.push(state.columns.map(() => ""));
      draw();
      cellInput(state.rows.length - 1, focus.col)?.focus();
    }),
    button("+ Column", "btn sc-chart-small", () => {
      state.columns.push("");
      state.rows.forEach((r) => r.push(""));
      draw();
      cellInput(-1, state.columns.length - 1)?.focus();
    }),
    button(tx("editor.chart_dialog.delete_row"), "btn sc-chart-small", () => {
      if (focus.row < 0 || state.rows.length <= 1) return;
      state.rows.splice(focus.row, 1);
      draw();
      changed();
    }),
    button(tx("editor.chart_dialog.delete_column"), "btn sc-chart-small", () => {
      if (state.columns.length <= 2) return;
      const c = focus.col;
      state.columns.splice(c, 1);
      state.rows.forEach((r) => r.splice(c, 1));
      state.series = state.series.filter((s) => s !== c).map((s) => (s > c ? s - 1 : s));
      const shift = (i) => (i > c ? i - 1 : i);
      state.errors = Object.fromEntries(Object.entries(state.errors).filter(([s, e]) => Number(s) !== c && e !== c).map(([s, e]) => [shift(Number(s)), shift(e)]));
      if (state.x === c) state.x = 0;
      else if (state.x > c) state.x -= 1;
      draw();
      changed();
    }),
  );
  const summary = element("button", "sc-chart-summary");
  summary.type = "button";
  summary.title = tx("editor.chart_dialog.go_to_the_next_cell");
  let step = -1;
  summary.addEventListener("click", () => {
    const marked = notes.filter((n) => n.note !== "empty");
    if (!marked.length) return;
    step = (step + 1) % marked.length;
    cellInput(marked[step].row, marked[step].col)?.focus();
  });
  const left = element("div", "sc-chart-left");
  left.append(hint, question, importLine, gridBox, gridButtons, summary);

  // Settings: the type, the axes, the labels, the legend.
  const kinds = element("div", "sc-viewswitch sc-chart-kinds");
  for (const [kind, label] of KINDS) {
    const b = button(label, "sc-chart-kind", () => {
      state.kind = kind;
      if (kind === "gantt") guessGantt();
      draw();
      changed();
    });
    b.dataset.kind = kind;
    kinds.append(b);
  }
  // The x axis: the app's dropdown, its list one of our menus.
  const xSelect = element("button", "sc-dropdown sc-chart-x");
  xSelect.type = "button";
  xSelect.setAttribute("aria-label", "X axis");
  xSelect.setAttribute("aria-haspopup", "menu");
  xSelect.setAttribute("aria-expanded", "false");
  const xText = element("span", "sc-dropdown-text");
  const chevron = iconElement("chevron_down", 16);
  chevron.classList.add("sc-dropdown-chevron");
  xSelect.append(xText, chevron);
  xSelect.addEventListener("click", () => {
    if (xSelect.getAttribute("aria-expanded") === "true") return;
    const items = state.columns.map((_, c) => [c, columnName(c)]);
    showMenu(
      xSelect,
      items,
      state.x,
      (c) => {
        state.x = c;
        state.series = state.series.filter((s) => s !== state.x);
        draw();
        changed();
      },
      () => xSelect.focus(),
    );
  });
  const seriesBox = element("div", "sc-chart-series");
  const xLabel = element("input", "sc-chart-input sc-chart-xlabel");
  const yLabel = element("input", "sc-chart-input sc-chart-ylabel");
  for (const [input, key] of [
    [xLabel, "xLabel"],
    [yLabel, "yLabel"],
  ]) {
    input.addEventListener("input", () => {
      state[key] = input.value;
      changed();
    });
  }
  const legend = element("input");
  legend.type = "checkbox";
  legend.addEventListener("change", () => {
    state.legend = legend.checked;
    changed();
  });
  const legendRow = element("label", "sc-chart-check");
  legendRow.append(legend, document.createTextNode(tx("editor.chart_dialog.legend")));
  const field = (label, control) => {
    const row = element("label", "sc-chart-field");
    row.append(element("span", "sc-chart-label", label), control);
    return row;
  };
  // More options (step 6c-1), folded at first (open when a chart edited uses them).
  const moreToggle = button("", "sc-chart-more", () => {
    moreOpen = !moreOpen;
    draw();
  });
  moreToggle.setAttribute("aria-expanded", "false");
  let moreOpen = !!chart && (state.logX || state.logY || state.stacked || state.palette === "grey" || Object.keys(state.errors).length > 0);
  const more = element("div", "sc-chart-moreopts");
  const check = (label, key) => {
    const box = element("input");
    box.type = "checkbox";
    box.addEventListener("change", () => {
      state[key] = box.checked;
      draw();
      changed();
    });
    const row = element("label", "sc-chart-check");
    row.append(box, document.createTextNode(` ${label}`));
    row.box = box;
    return row;
  };
  const logY = check(tx("editor.chart_dialog.log_y"), "logY");
  const logX = check(tx("editor.chart_dialog.log_x"), "logX");
  const switcher = (items, key, cls) => {
    const box = element("div", `sc-viewswitch ${cls}`);
    for (const [value, label] of items) {
      const b = button(label, "sc-chart-kind", () => {
        state[key] = value;
        draw();
        changed();
      });
      b.dataset.value = String(value);
      box.append(b);
    }
    box.sync = () => {
      for (const b of box.children) b.classList.toggle("on", b.dataset.value === String(state[key]));
    };
    return box;
  };
  const bars = switcher(
    [
      [false, tx("editor.chart_dialog.grouped")],
      [true, tx("editor.chart_dialog.stacked")],
    ],
    "stacked",
    "sc-chart-bars",
  );
  const palette = switcher(
    [
      ["colour", tx("editor.chart_dialog.colour")],
      ["grey", tx("editor.chart_dialog.greyscale")],
    ],
    "palette",
    "sc-chart-palette",
  );
  palette.title = tx("editor.chart_dialog.colour_colours_colour_blind_readers");
  const logRow = element("div", "sc-chart-logs");
  logRow.append(logY, logX);
  const barsField = field(tx("editor.chart_dialog.bars"), bars);
  // Error bars (step 6c-2): for each drawn series, None or a column of ± values; a
  // column chosen is no longer drawn as a series.
  const errorsBox = element("div", "sc-chart-errors");
  const errorsField = element("div", "sc-chart-field sc-chart-errorsfield");
  errorsField.append(element("span", "sc-chart-label", tx("editor.chart_dialog.error_bars")), errorsBox);
  const axesField = field(tx("editor.chart_dialog.axes"), logRow);
  more.append(axesField, barsField, field(tx("editor.chart_dialog.colours"), palette), errorsField);
  // A Gantt chart's settings: which column is which, and how times are read.
  const roleFields = ROLES.map(([key, label]) => {
    const optional = key === "group" || key === "done";
    const select = choiceButton(
      label,
      () => [...(optional ? [[-1, tx("editor.chart_dialog.none")]] : []), ...state.columns.map((_, c) => [c, columnName(c)])],
      () => state[key],
      (c) => {
        state[key] = c;
        state.ganttChosen = true;
        draw();
        changed();
      },
    );
    const row = field(label, select);
    row.sync = select.sync;
    return row;
  });
  const units = switcher(
    [
      ["days", tx("editor.chart_dialog.days")],
      ["weeks", tx("editor.chart_dialog.weeks")],
      ["months", tx("editor.chart_dialog.months")],
      ["quarters", tx("editor.chart_dialog.quarters")],
    ],
    "unit",
    "sc-chart-units",
  );
  const unitsField = field(tx("editor.chart_dialog.numbers"), units);
  const readAs = switcher(
    [
      [true, tx("editor.chart_dialog.day_month")],
      [false, tx("editor.chart_dialog.month_day")],
    ],
    "dayFirst",
    "sc-chart-readas",
  );
  const readAsField = field(tx("editor.chart_dialog.read_as"), readAs);
  const groupStyle = switcher(
    [
      ["legend", tx("editor.chart_dialog.colours_and_legend")],
      ["rows", tx("editor.chart_dialog.work_package_rows")],
    ],
    "groupStyle",
    "sc-chart-groupstyle",
  );
  const groupStyleField = field(tx("editor.chart_dialog.groups"), groupStyle);
  const wide = switcher(
    [
      [true, tx("editor.chart_dialog.page")],
      [false, tx("editor.chart_dialog.column")],
    ],
    "wide",
    "sc-chart-wide",
  );
  const wideField = field(tx("editor.chart_dialog.width"), wide);
  const preview = element("div", "sc-chart-preview");
  const img = element("img");
  img.alt = tx("editor.chart_dialog.chart_preview");
  preview.append(img);
  const status = element("div", "sc-chart-status", "");
  const right = element("div", "sc-chart-right");
  const seriesField = element("div", "sc-chart-field");
  seriesField.append(element("span", "sc-chart-label", tx("editor.chart_dialog.drawn")), seriesBox);
  const xField = field("X axis", xSelect);
  const xLabelField = field("X label", xLabel);
  const yLabelField = field("Y label", yLabel);
  right.append(kinds, xField, seriesField, ...roleFields, unitsField, readAsField, groupStyleField, wideField, xLabelField, yLabelField, legendRow, moreToggle, more, preview, status);

  const body = element("div", "sc-chart-body");
  body.append(left, right);
  const footer = element("div", "sc-chart-footer");
  const cancel = button(tx("common.cancel"), "btn", () => close());
  const insert = button(verb, "pri sc-chart-insert", async () => {
    insert.disabled = true;
    cancel.disabled = true;
    insert.textContent = chart ? tx("editor.chart_dialog.updating") : tx("editor.chart_dialog.inserting");
    try {
      const reply = await fetch(`/chart/${windowId()}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(spec()) });
      const json = await reply.json();
      if (json.error) {
        status.textContent = json.error;
        status.classList.add("warn");
        return;
      }
      close(false);
      onInsert(json.asset, !!json.wide);
    } catch {
      status.textContent = tx("editor.chart_dialog.the_chart_couldn_t_be", { value: chart ? "updated" : "inserted" });
      status.classList.add("warn");
    } finally {
      insert.disabled = false;
      cancel.disabled = false;
      insert.textContent = verb;
    }
  });
  footer.append(cancel, insert);
  card.append(title, body, footer);

  const cellInput = (row, col) => grid.querySelector(`input[data-row="${row}"][data-col="${col}"]`);

  // The columns drawn, guessed until chosen: those with numbers, not the x axis.
  // Error columns only for drawn series, never drawn themselves nor the x axis.
  function tidyErrors() {
    state.errors = Object.fromEntries(Object.entries(state.errors).filter(([s, e]) => state.series.includes(Number(s)) && !state.series.includes(e) && e !== state.x && e < state.columns.length));
  }

  function guessSeries() {
    if (state.seriesChosen) return;
    const errorColumns = Object.values(state.errors);
    const numeric = state.columns.map((_, c) => c !== state.x && !errorColumns.includes(c) && state.rows.some((r) => isNumber(r[c] || "")));
    const guess = numeric.flatMap((n, c) => (n ? [c] : []));
    state.series = guess.length ? guess : state.columns.length > 1 ? [state.x === 0 ? 1 : 0] : [];
  }

  const columnName = (c) => state.columns[c]?.trim() || `Column ${c + 1}`;

  // A Gantt chart's columns guessed until chosen: the first two of times are Start and
  // End, the first other one the task, another text column with repeats the group, a
  // column of numbers whose name says so the done share.
  function guessGantt() {
    if (state.ganttChosen) return;
    const cells = (c) => state.rows.map((r) => (r[c] || "").trim()).filter(Boolean);
    const timeLike = (c) => {
      const filled = cells(c);
      return filled.length > 0 && filled.filter((t) => TIME.test(t) || isNumber(t)).length >= filled.length / 2;
    };
    const columns = state.columns.map((_, c) => c);
    const done = columns.find((c) => DONE_HEADER.test(state.columns[c] || "") && cells(c).some(isNumber)) ?? -1;
    const times = columns.filter((c) => c !== done && timeLike(c));
    const task = columns.find((c) => c !== done && !times.includes(c)) ?? 0;
    const group = columns.find((c) => {
      if (c === task || c === done || times.includes(c)) return false;
      const filled = cells(c);
      return filled.length > 1 && new Set(filled).size < filled.length;
    });
    Object.assign(state, { x: task, start: times[0] ?? -1, end: times[1] ?? -1, group: group ?? -1, done });
  }

  function spec() {
    const named = (c) => state.columns[c]?.trim() || "";
    if (state.kind === "gantt") {
      return {
        kind: "gantt",
        columns: state.columns.map((c) => c.trim()),
        rows: state.rows,
        x: state.x,
        series: [],
        x_label: state.xLabel ?? "",
        y_label: "",
        legend: state.legend,
        palette: state.palette,
        start: state.start,
        end: state.end,
        group: state.group,
        done: state.done,
        group_style: state.groupStyle,
        day_first: state.dayFirst,
        unit: state.unit,
        wide: state.wide,
      };
    }
    return {
      kind: state.kind,
      columns: state.columns.map((c, i) => c.trim() || (state.series.includes(i) ? `Series ${state.series.indexOf(i) + 1}` : "")),
      rows: state.rows,
      x: state.x,
      series: state.series,
      x_label: state.xLabel ?? named(state.x),
      y_label: state.yLabel ?? (state.series.length === 1 ? named(state.series[0]) : ""),
      legend: state.legend,
      log_x: state.logX,
      log_y: state.logY,
      stacked: state.stacked,
      palette: state.palette,
      errors: state.errors,
    };
  }

  // Whether the x axis is numbers (charts.py numeric_x): Log X only then.
  const numericX = () => state.kind === "scatter" || (state.kind === "line" && state.rows.some((r) => (r[state.x] || "").trim()) && state.rows.every((r) => !(r[state.x] || "").trim() || isNumber(r[state.x])));

  // The grid and the settings drawn from the state (the preview asked for after).
  function draw() {
    guessSeries();
    if (state.kind === "gantt") guessGantt();
    tidyErrors();
    const active = document.activeElement;
    const keep = active?.dataset?.row !== undefined ? { row: Number(active.dataset.row), col: Number(active.dataset.col), at: active.selectionStart } : null;
    grid.replaceChildren();
    const head = element("tr");
    head.append(element("th", "sc-chart-corner"));
    state.columns.forEach((name, c) => {
      const th = element("th");
      th.append(input(-1, c, name, placeholderOf(c)));
      head.append(th);
    });
    grid.append(head);
    state.rows.forEach((row, r) => {
      const tr = element("tr");
      tr.append(element("td", "sc-chart-rownum", String(r + 1)));
      row.forEach((cell, c) => {
        const td = element("td");
        td.append(input(r, c, cell, ""));
        tr.append(td);
      });
      grid.append(tr);
    });
    mark();
    for (const b of kinds.children) b.classList.toggle("on", b.dataset.kind === state.kind);
    xText.textContent = columnName(state.x);
    seriesBox.replaceChildren();
    state.columns.forEach((_, c) => {
      if (c === state.x) return;
      const box = element("input");
      box.type = "checkbox";
      box.checked = state.series.includes(c);
      box.addEventListener("change", () => {
        state.seriesChosen = true;
        state.series = state.columns.map((__, i) => i).filter((i) => i !== state.x && (i === c ? box.checked : state.series.includes(i)));
        draw();
        changed();
      });
      const label = element("label", "sc-chart-check");
      label.append(box, document.createTextNode(` ${columnName(c)}`));
      seriesBox.append(label);
    });
    labels();
    legend.checked = state.legend;
    const gantt = state.kind === "gantt";
    const grouped = gantt && state.group >= 0 && state.rows.some((r) => (r[state.group] || "").trim());
    legendRow.style.display = (gantt ? grouped && state.groupStyle === "legend" : state.series.length > 1) ? "" : "none";
    for (const el of [xField, seriesField, yLabelField, axesField]) el.style.display = gantt ? "none" : "";
    for (const row of roleFields) {
      row.style.display = gantt ? "" : "none";
      row.sync();
    }
    unitsField.style.display = gantt && reading?.plain ? "" : "none";
    readAsField.style.display = gantt && reading?.ambiguous ? "" : "none";
    groupStyleField.style.display = grouped ? "" : "none";
    wideField.style.display = gantt && twoColumns ? "" : "none";
    for (const box of [units, groupStyle, wide]) box.sync();
    for (const b of readAs.children) b.classList.toggle("on", b.dataset.value === String(state.dayFirst ?? reading?.day_first));
    hint.textContent = gantt ? tx("editor.chart_dialog.one_task_per_row_its") : HINT;
    moreToggle.textContent = tx("editor.chart_dialog.more_options", { value: moreOpen ? "▾" : "▸" });
    moreToggle.setAttribute("aria-expanded", String(moreOpen));
    more.style.display = moreOpen ? "" : "none";
    logY.box.checked = state.logY;
    logX.box.checked = state.logX;
    logX.style.display = numericX() ? "" : "none";
    barsField.style.display = state.kind === "bar" && state.series.length > 1 ? "" : "none";
    bars.sync();
    palette.sync();
    errorsBox.replaceChildren();
    for (const s of state.series) {
      const taken = Object.entries(state.errors).filter(([k]) => Number(k) !== s).map(([, e]) => e);
      const items = [[-1, tx("editor.chart_dialog.none")], ...state.columns.map((_, c) => [c, columnName(c)]).filter(([c]) => c !== state.x && c !== s && !taken.includes(c))];
      errorsBox.append(
        dropdown(`${columnName(s)} ±`, items, state.errors[s] ?? -1, (e) => {
          if (e < 0) delete state.errors[s];
          else {
            state.errors[s] = e;
            state.series = state.series.filter((c) => c !== e);
            state.seriesChosen = true;
          }
          draw();
          changed();
        }),
      );
    }
    errorsField.style.display = state.series.length && !gantt ? "" : "none";
    if (keep) {
      const back = cellInput(keep.row, keep.col);
      if (back) {
        back.focus();
        try {
          back.setSelectionRange(keep.at, keep.at);
        } catch {
          /* not a text field */
        }
      }
    }
  }

  // The axis labels follow the column names until typed.
  function labels() {
    xLabelField.firstChild.textContent = state.kind === "gantt" ? tx("editor.chart_dialog.time_label") : "X label";
    const s = spec();
    if (state.xLabel === null) xLabel.value = s.x_label;
    if (state.yLabel === null) yLabel.value = s.y_label;
    xLabel.placeholder = tx("editor.chart_dialog.none");
    yLabel.placeholder = tx("editor.chart_dialog.none");
  }

  function input(row, col, value, placeholder) {
    const el = element("input", row < 0 ? "sc-chart-head" : "sc-chart-cell");
    el.value = value;
    el.placeholder = placeholder;
    el.dataset.row = String(row);
    el.dataset.col = String(col);
    el.spellcheck = false;
    el.setAttribute("aria-label", row < 0 ? tx("editor.chart_dialog.name_of_column", { value: col + 1 }) : tx("editor.chart_dialog.row_column", { value: row + 1, value_2: col + 1 }));
    el.addEventListener("focus", () => (focus = { row, col }));
    el.addEventListener("input", () => {
      if (row < 0) state.columns[col] = el.value;
      else state.rows[row][col] = el.value;
      if (row < 0) {
        // Names show in the settings; the grid stays as typed.
        xText.textContent = columnName(state.x);
        for (const [i, label] of [...seriesBox.children].entries()) label.lastChild.textContent = ` ${columnName(state.columns.map((_, c) => c).filter((c) => c !== state.x)[i])}`;
        labels();
      } else if (!state.seriesChosen) {
        const before = state.series.join();
        guessSeries();
        if (state.series.join() !== before) draw();
      }
      changed();
    });
    el.addEventListener("paste", (event) => {
      const text = event.clipboardData?.getData("text/plain") || "";
      if (!text.includes("\t") && !text.includes("\n")) return; // one cell: as typed
      event.preventDefault();
      paste(row, col, pastedRows(text));
    });
    el.addEventListener("keydown", (event) => {
      const go = (r, c) => {
        const next = cellInput(r, c);
        if (next) {
          event.preventDefault();
          next.focus();
          next.select();
        }
      };
      if (event.key === "Enter" || event.key === "ArrowDown") {
        if (event.key === "Enter" && row === state.rows.length - 1) {
          state.rows.push(state.columns.map(() => ""));
          draw();
        }
        go(row + 1, col);
      } else if (event.key === "ArrowUp") go(row - 1, col);
    });
    return el;
  }

  // Pasted cells from (row, col) on, the grid growing to hold them. Pasted at the top
  // left of an empty grid, a first row of names above numbers names the columns.
  function paste(row, col, cells) {
    const empty = state.rows.every((r) => r.every((c) => !c.trim())) && state.columns.every((c) => !c.trim());
    const named = cells.length > 1 && cells[0].every((c) => c && !isNumber(c)) && cells.slice(1).some((r) => r.some(isNumber));
    if (empty && row <= 0 && col === 0 && named) {
      state.columns = [...cells[0]];
      cells = cells.slice(1);
      row = 0;
    } else if (row < 0) {
      cells[0].forEach((name, i) => {
        while (state.columns.length <= col + i) addColumn();
        state.columns[col + i] = name;
      });
      cells = cells.slice(1);
      row = 0;
    }
    const width = Math.max(state.columns.length, col + Math.max(...cells.map((r) => r.length), 0));
    while (state.columns.length < width) addColumn();
    state.rows.forEach((r) => {
      while (r.length < width) r.push("");
    });
    cells.forEach((cellsOfRow, i) => {
      while (state.rows.length <= row + i) state.rows.push(state.columns.map(() => ""));
      cellsOfRow.forEach((cell, j) => (state.rows[row + i][col + j] = cell));
    });
    // Empty rows left over at the end go.
    while (state.rows.length > 1 && state.rows.at(-1).every((c) => !c.trim()) && state.rows.length > row + cells.length) state.rows.pop();
    draw();
    changed();
  }
  function addColumn() {
    state.columns.push("");
    state.rows.forEach((r) => r.push(""));
  }

  // The file read by Sciribe with the choices picked so far; the grid replaced by it.
  async function readFile(file, choices) {
    importButton.disabled = true;
    importButton.textContent = tx("editor.chart_dialog.importing");
    try {
      const params = new URLSearchParams({ name: file.name });
      for (const [key, value] of Object.entries(choices)) params.set(key, String(value));
      const reply = await fetch(`/chart/${windowId()}/import?${params}`, { method: "POST", body: file });
      const json = await reply.json();
      if (!backdrop.isConnected) return;
      if (json.error) {
        status.textContent = json.error;
        status.classList.add("warn");
        return;
      }
      imported = { file, choices, reply: json };
      const width = Math.max(2, json.columns.length);
      state.columns = Array.from({ length: width }, (_, c) => json.columns[c] ?? "");
      state.rows = json.rows.map((r) => Array.from({ length: width }, (_, c) => r[c] ?? ""));
      Object.assign(state, { x: 0, series: [], seriesChosen: false, xLabel: null, yLabel: null, errors: {}, ganttChosen: false });
      notes = [];
      step = -1;
      status.textContent = "";
      status.classList.remove("warn");
      showImport();
      draw();
      changed();
    } catch {
      if (backdrop.isConnected) {
        status.textContent = tx("editor.chart_dialog.the_file_couldn_t_be");
        status.classList.add("warn");
      }
    } finally {
      importButton.disabled = false;
      importButton.textContent = tx("editor.chart_dialog.import_file");
    }
  }
  const pick = (key, value) => readFile(imported.file, { ...imported.choices, [key]: value });

  // The question about the file, if any, and the line of what was chosen.
  function showImport() {
    const { reply, file } = imported;
    question.replaceChildren();
    question.style.display = reply.question ? "" : "none";
    if (reply.question) {
      question.append(element("div", "sc-chart-qtext", reply.question.text));
      const choices = element("div", "sc-chart-choices");
      for (const choice of reply.question.choices) {
        const b = button("", "sc-chart-choice", () => pick(reply.question.key, choice.value));
        b.append(element("span", "sc-chart-choicelabel", choice.label));
        if (choice.preview?.length) {
          const table = element("table", "sc-chart-minitable");
          for (const row of choice.preview) {
            const tr = element("tr");
            for (const cell of row) tr.append(element("td", "", cell));
            table.append(tr);
          }
          b.append(table);
        }
        choices.append(b);
      }
      question.append(choices);
    }
    importLine.replaceChildren(element("span", "sc-chart-filename", file.name));
    const { chosen, options } = reply;
    if (options.sheet?.length > 1) importLine.append(dropdown(tx("editor.chart_dialog.sheet"), options.sheet.map((s) => [s, s]), chosen.sheet, (v) => pick("sheet", v)));
    if (options.sep) importLine.append(dropdown(tx("editor.chart_dialog.separator"), options.sep.map((s) => [s, SEPARATORS[s] || s]), chosen.sep, (v) => pick("sep", v)));
    if (options.decimal) importLine.append(dropdown(tx("editor.chart_dialog.decimal"), options.decimal.map((d) => [d, DECIMALS[d] || d]), chosen.decimal, (v) => pick("decimal", v)));
    importLine.append(
      dropdown(
        tx("editor.chart_dialog.first_row"),
        [
          [true, tx("editor.chart_dialog.names")],
          [false, tx("editor.chart_dialog.data")],
        ],
        chosen.header,
        (v) => pick("header", v),
      ),
    );
    if (reply.note) importLine.append(element("span", "sc-chart-importnote", reply.note));
    importLine.style.display = "";
  }

  // The header's placeholder: the column's role.
  function placeholderOf(c) {
    if (state.kind === "gantt") return ROLES.find(([key]) => state[key] === c)?.[1] ?? "";
    return c === state.x ? "Labels" : `Series ${c}`;
  }

  // A dropdown for a setting: `items()` and `value()` read when it opens and syncs.
  function choiceButton(label, items, value, onPick) {
    const b = element("button", "sc-dropdown sc-chart-x");
    b.type = "button";
    b.setAttribute("aria-label", label);
    b.setAttribute("aria-haspopup", "menu");
    b.setAttribute("aria-expanded", "false");
    const text = element("span", "sc-dropdown-text");
    const down = iconElement("chevron_down", 16);
    down.classList.add("sc-dropdown-chevron");
    b.append(text, down);
    b.sync = () => (text.textContent = items().find(([v]) => v === value())?.[1] ?? tx("editor.chart_dialog.none"));
    b.addEventListener("click", () => {
      if (b.getAttribute("aria-expanded") === "true") return;
      showMenu(b, items(), value(), (v) => v !== value() && onPick(v), () => b.focus());
    });
    return b;
  }

  function dropdown(label, items, value, onPick) {
    const wrap = element("span", "sc-chart-importfield");
    const b = element("button", "sc-dropdown sc-chart-importdrop");
    b.type = "button";
    b.setAttribute("aria-label", label);
    b.setAttribute("aria-haspopup", "menu");
    b.setAttribute("aria-expanded", "false");
    const down = iconElement("chevron_down", 16);
    down.classList.add("sc-dropdown-chevron");
    b.append(element("span", "sc-dropdown-text", items.find(([v]) => v === value)?.[1] ?? ""), down);
    b.addEventListener("click", () => {
      if (b.getAttribute("aria-expanded") === "true") return;
      showMenu(b, items, value, (v) => v !== value && onPick(v), () => b.focus());
    });
    wrap.append(element("span", "sc-chart-importlabel", label), b);
    return wrap;
  }

  // The marks from the last preview: text in amber, cells read another way to check.
  function mark() {
    for (const el of grid.querySelectorAll("input.sc-chart-cell")) {
      el.classList.remove("text", "read", "log");
      el.removeAttribute("title");
    }
    for (const n of notes) {
      const el = cellInput(n.row, n.col);
      if (!el || n.note === "empty") continue;
      el.classList.add(n.note);
      el.title = TITLES[n.note]?.(state.kind === "gantt") ?? "";
    }
    const text = notes.filter((n) => n.note === "text").length;
    const read = notes.filter((n) => n.note === "read").length;
    const log = notes.filter((n) => n.note === "log").length;
    const order = notes.filter((n) => n.note === "order").length;
    const empty = notes.filter((n) => n.note === "empty" && state.rows[n.row]?.some((c) => c.trim())).length;
    const parts = [];
    const what = state.kind === "gantt" ? "times" : "numbers";
    if (text) parts.push(tx("editor.chart_dialog.cell_can_t_be_read", { text, value: text > 1 ? "s" : "", what }));
    if (read) parts.push(tx("editor.chart_dialog.read_as_to_check", { read, value: state.kind === "gantt" ? "dates" : "numbers" }));
    if (order) parts.push(tx("editor.chart_dialog.end_before_the_start", { order, value: order > 1 ? "" : "s" }));
    if (log) parts.push(tx("editor.chart_dialog.not_drawn_on_a_log_2", { log }));
    if (empty) parts.push(`${empty} empty`);
    summary.textContent = parts.join(" · ");
    summary.style.display = parts.length ? "" : "none";
    summary.classList.toggle("warn", text + log + order > 0);
  }

  function changed() {
    clearTimeout(timer);
    timer = setTimeout(refresh, 300);
  }

  async function refresh() {
    const ask = ++asked;
    if (!img.src) status.textContent = tx("editor.chart_dialog.drawing");
    try {
      const reply = await fetch(`/chart/${windowId()}/preview`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(spec()) });
      const json = await reply.json();
      if (ask !== asked || !backdrop.isConnected) return;
      img.src = `data:image/svg+xml;base64,${btoa(unescape(encodeURIComponent(json.svg)))}`;
      notes = json.notes || [];
      const shown = JSON.stringify([reading, twoColumns]);
      reading = json.reading || null;
      twoColumns = !!json.two_columns;
      if (JSON.stringify([reading, twoColumns]) !== shown) draw();
      mark();
      status.classList.remove("warn");
      if (state.kind === "gantt") status.textContent = state.start < 0 && state.end < 0 ? tx("editor.chart_dialog.choose_the_start_and_end") : json.drawable ? "" : tx("editor.chart_dialog.no_task_has_a_start");
      else status.textContent = !state.series.length ? tx("editor.chart_dialog.choose_a_column_to_draw") : json.drawable ? "" : tx("editor.chart_dialog.the_columns_drawn_have_no");
    } catch {
      if (ask === asked) status.textContent = tx("editor.chart_dialog.the_preview_couldn_t_be");
    }
  }

  function close(cancelled = true) {
    clearTimeout(timer);
    backdrop.remove();
    document.removeEventListener("keydown", onKey, true);
    if (cancelled) onClose?.();
  }
  function onKey(event) {
    if (event.key === "Escape" && !document.querySelector(".sc-st-menu")) {
      event.preventDefault();
      event.stopPropagation();
      close();
    }
  }
  document.addEventListener("keydown", onKey, true);
  backdrop.addEventListener("mousedown", (event) => {
    if (event.target === backdrop) close();
  });

  const closeX = button("", "sc-chart-close", () => close());
  closeX.setAttribute("aria-label", tx("common.close"));
  closeX.append(iconElement("dismiss", 16));
  card.append(closeX);

  if (chart) {
    const s = spec();
    state.xLabel = (chart.x_label ?? "") === s.x_label ? null : chart.x_label ?? "";
    state.yLabel = (chart.y_label ?? "") === s.y_label ? null : chart.y_label ?? "";
  }
  document.body.append(backdrop);
  draw();
  refresh();
  // The first cell, again while the Insert menu fades out (it takes the focus back).
  const first = () => cellInput(-1, 0)?.focus();
  first();
  let tries = 0;
  const refocus = () => {
    if (!backdrop.isConnected) return;
    if (!card.contains(document.activeElement)) first();
    if (++tries < 12) setTimeout(refocus, 50);
  };
  setTimeout(refocus, 50);
  return { close, state };
}
