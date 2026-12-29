// Keyboard shortcuts (PLAN.md §2.5). A shortcut is written as in
// keybindings.yaml, e.g. "Mod+Shift+S": Mod is ⌘ on macOS and Ctrl elsewhere.
// See sciribe/core/shortcuts.py for the full grammar.

export const MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);

// The physical keys of the punctuation, for layouts where Shift changes the character.
const CODES = {
  "/": "Slash", "=": "Equal", "-": "Minus", ",": "Comma", ".": "Period", ";": "Semicolon",
  "'": "Quote", "[": "BracketLeft", "]": "BracketRight", "\\": "Backslash", "`": "Backquote",
};
const NAMED = {
  Enter: "Enter", Tab: "Tab", Space: " ", Backspace: "Backspace", Delete: "Delete", Escape: "Escape",
  Up: "ArrowUp", Down: "ArrowDown", Left: "ArrowLeft", Right: "ArrowRight",
};

function parse(text) {
  const parts = text.split("+");
  const key = parts.pop();
  return { mod: parts.includes("Mod"), alt: parts.includes("Alt"), shift: parts.includes("Shift"), key };
}

export function matches(event, text) {
  if (!text) return false;
  const c = parse(text);
  const mod = MAC ? event.metaKey : event.ctrlKey;
  const other = MAC ? event.ctrlKey : event.metaKey;
  if (mod !== c.mod || other || event.altKey !== c.alt) return false;
  const k = c.key;
  if (/^[A-Z]$/.test(k)) {
    if (event.shiftKey !== c.shift) return false;
    // The letter typed (so Dvorak and AZERTY users get their letters); with ⌥ or
    // a non-Latin layout, where the character differs, the key's place.
    if (/^[a-z]$/i.test(event.key)) return event.key.toUpperCase() === k;
    return event.code === "Key" + k;
  }
  if (/^[0-9]$/.test(k)) return event.shiftKey === c.shift && (event.key === k || event.code === "Digit" + k);
  if (k.length === 1) {
    // Some layouts need Shift to type the character, so a match on the
    // character ignores Shift unless the shortcut asks for it.
    if (event.key === k) return c.shift ? event.shiftKey : true;
    return event.code === CODES[k] && event.shiftKey === c.shift;
  }
  if (event.shiftKey !== c.shift) return false;
  return /^F\d+$/.test(k) ? event.key === k : event.key === NAMED[k];
}

// The action whose keys were pressed, if any.
export function findAction(event, bindings) {
  for (const [action, keys] of Object.entries(bindings || {})) {
    if (matches(event, keys)) return action;
  }
  return null;
}

// Keys pressed, written as in keybindings.yaml ("" while only modifiers are down).
export function keysOf(event) {
  if (["Meta", "Control", "Alt", "Shift"].includes(event.key)) return "";
  let key = null;
  if (/^Key[A-Z]$/.test(event.code)) key = /^[a-z]$/i.test(event.key) ? event.key.toUpperCase() : event.code.slice(3);
  else if (/^Digit[0-9]$/.test(event.code)) key = event.code.slice(5);
  else if (/^F\d+$/.test(event.key)) key = event.key;
  else {
    const named = Object.entries(NAMED).find(([, k]) => k === event.key);
    if (named) key = named[0];
    else {
      const punct = Object.entries(CODES).find(([, code]) => code === event.code);
      if (punct) key = punct[0];
    }
  }
  if (!key) return "";
  const mods = [];
  if (MAC ? event.metaKey : event.ctrlKey) mods.push("Mod");
  if (event.altKey) mods.push("Alt");
  if (event.shiftKey) mods.push("Shift");
  return [...mods, key].join("+");
}

// While Settings records new keys, shortcuts do nothing.
export const recording = { active: false };

// The window's own shortcuts (New, Save, ⌘/ …). Listening in the capture phase
// lets them win over the editors (CodeMirror's ⌘/ would comment a line).
export function createWindowShortcuts(bindings, onAction) {
  let current = bindings || {};
  const listener = (event) => {
    if (recording.active || event.repeat) return;
    const action = findAction(event, current);
    if (!action) return;
    event.preventDefault();
    event.stopPropagation();
    onAction(action);
  };
  window.addEventListener("keydown", listener, true);
  return {
    setBindings(value) {
      current = value || {};
    },
    destroy() {
      window.removeEventListener("keydown", listener, true);
    },
  };
}

// Records the next keys pressed (for Settings). onKeys gets the keys, or null
// for Escape (cancel).
export function recordKeys(onKeys) {
  recording.active = true;
  const listener = (event) => {
    event.preventDefault();
    event.stopPropagation();
    if (event.key === "Escape" && !event.metaKey && !event.ctrlKey && !event.altKey && !event.shiftKey) {
      stop();
      onKeys(null);
      return;
    }
    const keys = keysOf(event);
    if (!keys) return; // a modifier on its own: wait for the key
    stop();
    onKeys(keys);
  };
  function stop() {
    recording.active = false;
    window.removeEventListener("keydown", listener, true);
  }
  window.addEventListener("keydown", listener, true);
  return stop;
}
