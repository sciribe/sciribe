// The mockup's fonts, served with the app (no requests to font services; PLAN.md §2.7).
// Only the Latin and Latin-extended subsets are copied: enough for English,
// German, French and Norwegian. Japanese falls back to the system's fonts.
// All three families are under the SIL Open Font License.
export const FONTS = [
  ["inter", ["400", "500", "600", "700"]],
  ["source-serif-4", ["400", "400-italic", "600", "700", "700-italic"]],
  ["jetbrains-mono", ["400", "500"]],
];
export const SUBSETS = ["latin", "latin-ext"];
