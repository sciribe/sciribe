// Fits the toolbar to one row (PLAN.md §2.2). When the window gets narrower, it
// takes steps until everything fits: 1 the AI button shows only its icon (the status
// bar names the model), 2 Track changes and Preview lose their labels, 3 the inserts,
// 4 the lists, quotation and alignment, 5 subscript and superscript move into the
// "⋯" menu. Each step is a class on <body> (sc-tb-fit-1 … sc-tb-fit-5), so the CSS
// hides the toolbar's groups and shows them in the "⋯" menu, which lives outside
// the toolbar. If even that is too wide, the toolbar wraps (sc-tb-wrap).
const STEPS = 5;

export function fitToolbar(bar) {
  let step = -1;
  const setStep = (n) => {
    if (n === step) return;
    step = n;
    for (let i = 1; i <= STEPS; i++) document.body.classList.toggle(`sc-tb-fit-${i}`, i <= n);
  };
  const overflows = () => bar.scrollWidth > bar.clientWidth + 1;
  const fit = () => {
    document.body.classList.remove("sc-tb-wrap");
    setStep(0);
    let n = 0;
    while (overflows() && n < STEPS) setStep(++n);
    if (overflows()) document.body.classList.add("sc-tb-wrap");
  };
  let frame = 0;
  const later = () => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(fit);
  };
  // The bar's width follows the window; its content changes with the model's name.
  // Only a new width counts: wrapping changes the height, which must not refit.
  let width = -1;
  const resize = new ResizeObserver(() => {
    if (bar.clientWidth === width) return;
    width = bar.clientWidth;
    later();
  });
  resize.observe(bar);
  const content = new MutationObserver(later);
  content.observe(bar, { subtree: true, characterData: true, childList: true });
  fit();
  return {
    fit,
    destroy() {
      resize.disconnect();
      content.disconnect();
      cancelAnimationFrame(frame);
      setStep(0);
      document.body.classList.remove("sc-tb-wrap");
    },
  };
}
