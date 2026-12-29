// Browser side of Sciribe's Word view and PDF panel (PLAN.md §2.3).
// Bundled by Vite into dist/index.js (fonts: dist/fonts/fonts.css) and
// imported by the NiceGUI Vue components as "sciribe-components".

export { createWordEditor } from "./word_editor.js";
export { PdfView } from "./pdf_view.js";
export { createWindowShortcuts, recordKeys } from "./shortcuts.js";
export { createFindBar } from "./find.js";
export { createAnswerView, renderAnswer } from "./ai_answer.js";
export { fitToolbar } from "./toolbar_fit.js";
export { toolbarTips } from "./tooltips.js";
