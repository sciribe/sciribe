// Tooltips for the toolbar's buttons (PLAN.md §2.2, §2.11). The buttons carry their
// tooltip as a `title` (name, shortcut, and why a greyed one is greyed). The web
// engine's own tooltip shows late, and in the desktop window sometimes not at all,
// so on hover the title moves into data-sc-tip and a Fluent tooltip shows instead.
const DELAY = 300; // ms before showing; moving on to a neighbour shows it at once
const GAP = 4; // px between the button and the tooltip

export function toolbarTips(bar) {
  const tip = document.createElement("div");
  tip.className = "sc-tooltip";
  tip.setAttribute("role", "tooltip");
  tip.hidden = true;
  document.body.appendChild(tip);

  let target = null;
  let timer = 0;
  let warm = false; // a tooltip was just shown: the next one needs no delay

  const textOf = (el) => {
    // The title can be set again from Python (a new shortcut, a new status).
    const title = el.getAttribute("title");
    if (title) {
      el.setAttribute("data-sc-tip", title);
      el.removeAttribute("title");
    }
    return el.getAttribute("data-sc-tip") || "";
  };
  const place = () => {
    const r = target.getBoundingClientRect();
    tip.hidden = false;
    const w = tip.offsetWidth;
    const left = Math.min(Math.max(4, r.left + r.width / 2 - w / 2), innerWidth - w - 4);
    tip.style.left = `${left}px`;
    tip.style.top = `${r.bottom + GAP}px`;
  };
  const show = () => {
    if (!target || !target.isConnected) return hide();
    tip.textContent = textOf(target);
    if (!tip.textContent) return hide();
    place();
    warm = true;
  };
  const hide = () => {
    clearTimeout(timer);
    tip.hidden = true;
  };
  const over = (e) => {
    const el = e.target.closest?.("[title], [data-sc-tip]");
    if (el === target) return;
    hide();
    target = el && bar.contains(el) ? el : null;
    if (!target) return;
    textOf(target); // keep the engine's own tooltip from showing as well
    timer = setTimeout(show, warm ? 0 : DELAY);
  };
  const leave = (e) => {
    if (bar.contains(e.relatedTarget)) return;
    target = null;
    hide();
    timer = setTimeout(() => (warm = false), 500);
  };
  const press = () => {
    target = null;
    hide();
  };

  bar.addEventListener("mouseover", over);
  bar.addEventListener("mouseleave", leave);
  bar.addEventListener("mousedown", press);
  window.addEventListener("blur", press);
  window.addEventListener("keydown", press);
  window.addEventListener("scroll", press, true);
  return {
    destroy() {
      hide();
      tip.remove();
      bar.removeEventListener("mouseover", over);
      bar.removeEventListener("mouseleave", leave);
      bar.removeEventListener("mousedown", press);
      window.removeEventListener("blur", press);
      window.removeEventListener("keydown", press);
      window.removeEventListener("scroll", press, true);
    },
  };
}
