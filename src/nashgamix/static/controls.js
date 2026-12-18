const $ = (id) => document.getElementById(id);

const paths = {
  folder: "M3 19V5a1 1 0 0 1 1-1h5l2 3h9a1 1 0 0 1 1 1v2M3 19l3-9h16l-3 9H3z",
  books: "M4 4v16M8 4v16M12 5v15M16 4l5 15",
  down: "m6 9 6 6 6-6",
  left: "m15 6-6 6 6 6",
  right: "m9 6 6 6-6 6",
  help: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M9 9a3 3 0 1 1 4 3c-1 .4-1 1-1 2M12 17v.1",
  file: "M5 3h9l5 5v13H5zM14 3v6h5M9 13h6M9 17h4",
  plus: "M12 5v14M5 12h14",
  close: "M6 6l12 12M6 18 18 6",
  save: "M4 3h13l4 4v14H3V3h1M7 3v6h9V3M7 21v-8h10v8",
  code: "m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16",
  grid: "M3 4h18v16H3zM3 10h18M3 15h18M10 4v16",
  undo: "M4 11h10a6 6 0 0 1 6 6v2M10 5l-6 6 6 6",
  redo: "M20 11H10a6 6 0 0 0-6 6v2M14 5l6 6-6 6",
  copy: "M9 9h12v12H9zM15 5V3H3v12h2",
  settings: "M4 6h6m4 0h6M4 12h11m4 0h1M4 18h2m4 0h10M10 4h4v4h-4zM15 10h4v4h-4zM6 16h4v4H6z",
  play: "M6 4v16l13-8z",
  chart: "M4 4v16h16M9 15v-4m5 4V5m5 10V9",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
  check: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0m-14 0 3 3 5-6",
  tensor: "m12 2 9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10",
  bimatrix: "M3 3h13v13H3zM8 20h12V8M3 9h13M9 3v13",
  matrix: "M3 3h18v18H3zM9 3v18M15 3v18M3 9h18M3 15h18",
  warning: "M12 3 2 21h20L12 3zm0 6v5m0 3v.1",
  tick: "m5 12 4 4L19 6",
  target:
    "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 1v5m0 12v5M1 12h5m12 0h5M14 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0",
  minus: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M8 12h8",
  layers: "m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5",
  cpu: "M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3m6 4h-2m2 6h-2m-4 6v-2m-6 2v-2M2 9h3m-3 6h3",
};

function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  const path = document.createElementNS(ns, "path");

  for (const [k, v] of Object.entries({
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    "stroke-width": "1.75",
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
    "aria-hidden": "true",
  })) {
    svg.setAttribute(k, v);
  }

  path.setAttribute("d", paths[name]);
  svg.append(path);

  return svg;
}

document
  .querySelectorAll("[data-icon]")
  .forEach((node) => node.replaceWith(icon(node.dataset.icon)));

function el(tag, cls, text) {
  const node = document.createElement(tag);

  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;

  return node;
}

function button(label, fn, cls) {
  const b = el("button", cls, label);
  b.onclick = fn;

  return b;
}

// A single floating listbox escapes the editor's scroll containers.
// Its trigger keeps focus. The original select owns the value and change event.
let popup = null,
  pickerID = 0;

const listbox = el("div", "picker-list");
listbox.id = "picker-list";

listbox.setAttribute("role", "listbox");

listbox.hidden = true;

document.body.append(listbox);

function dismissPicker() {
  if (!popup) return;

  popup.trigger.setAttribute("aria-expanded", "false");
  popup.trigger.removeAttribute("aria-activedescendant");

  listbox.hidden = true;

  listbox.replaceChildren();

  popup = null;
}

function positionPicker() {
  const { trigger, kind } = popup;
  const bounds = trigger.getBoundingClientRect();

  const gap = 7,
    edge = 12;

  const widths = { examples: 316, mode: 368, format: 248, backend: 226, equilibrium: 240 };
  const width = Math.min(innerWidth - 2 * edge, Math.max(bounds.width, widths[kind] || 154));

  const below = innerHeight - bounds.bottom - edge - gap,
    above = bounds.top - edge - gap;

  listbox.style.width = width + "px";
  listbox.style.maxHeight = "none";
  const height = Math.min(398, listbox.scrollHeight + 2);
  const up = height > below && above > below;
  const available = Math.max(100, up ? above : below);
  listbox.style.maxHeight = Math.min(398, available) + "px";

  const x = ["examples", "equilibrium", "backend"].includes(kind)
    ? bounds.right - width
    : bounds.left;

  listbox.style.left = Math.max(edge, Math.min(x, innerWidth - edge - width)) + "px";

  listbox.style.top =
    Math.max(edge, up ? bounds.top - gap - listbox.offsetHeight : bounds.bottom + gap) + "px";

  listbox.dataset.side = up ? "above" : "below";
}

function highlightOption(i, scroll = true) {
  if (!popup) return;

  listbox.children[popup.active]?.classList.remove("focused");

  const node = listbox.children[i];

  node.classList.add("focused");

  popup.active = i;

  popup.trigger.setAttribute("aria-activedescendant", node.id);

  if (!scroll) return;
  if (node.offsetTop < listbox.scrollTop) listbox.scrollTop = node.offsetTop - 5;

  if (node.offsetTop + node.offsetHeight > listbox.scrollTop + listbox.clientHeight)
    listbox.scrollTop = node.offsetTop + node.offsetHeight - listbox.clientHeight + 5;
}

function pick(i) {
  const { trigger, commit } = popup;

  dismissPicker();
  trigger.focus({ preventScroll: true });
  commit(i);
}

function pickerIcon(item) {
  if (item.file) return el("span", "type-" + item.file, item.file.toUpperCase());

  return item.icon ? icon(item.icon) : null;
}

function openPicker(trigger, kind, config) {
  dismissPicker();

  const { items, selected, commit, title } = config();

  if (!items.length) return;

  popup = { trigger, items, kind, commit, active: -1, search: "", stamp: 0 };

  trigger.setAttribute("aria-expanded", "true");

  listbox.className = "picker-list picker-" + kind;

  listbox.setAttribute("aria-label", title);

  items.forEach((item, i) => {
    const row = el("div", "picker-item");
    row.id = "picker-row-" + i;

    row.setAttribute("role", "option");
    row.setAttribute("aria-selected", selected === i);
    row.setAttribute("aria-label", item.title);

    const leading = pickerIcon(item);

    if (leading) {
      const tile = el("span", "picker-icon");

      tile.append(leading);
      row.append(tile);
    }

    const text = el("span", "picker-text");

    text.append(el("span", "", item.title));

    if (item.note) text.append(el("small", "", item.note));

    row.append(text);

    if (selected === i) row.append(icon("tick"));

    row.onpointermove = (e) => {
      if (e.pointerType === "mouse") highlightOption(i, false);
    };

    row.onmousedown = (e) => e.preventDefault();
    row.onclick = () => pick(i);

    listbox.append(row);
  });

  listbox.hidden = false;
  listbox.scrollTop = 0;

  positionPicker();
  highlightOption(Math.max(0, selected));
}

function attachPicker(trigger, kind, config) {
  trigger.setAttribute("role", "combobox");
  trigger.setAttribute("aria-controls", listbox.id);
  trigger.setAttribute("aria-haspopup", "listbox");
  trigger.setAttribute("aria-expanded", "false");

  trigger.onclick = () =>
    popup?.trigger === trigger ? dismissPicker() : openPicker(trigger, kind, config);

  trigger.onkeydown = (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;

    if (e.key === "Tab" || e.key === "Escape") {
      dismissPicker();

      return;
    }

    const keys = ["ArrowDown", "ArrowUp", "Home", "End", " ", "Enter"];

    if (!keys.includes(e.key) && e.key.length !== 1) return;

    e.preventDefault();

    if (popup?.trigger !== trigger) {
      openPicker(trigger, kind, config);

      if (!popup || (keys.includes(e.key) && !["Home", "End"].includes(e.key))) return;
    }

    const { items, active } = popup;

    if (e.key === "Enter" || e.key === " ") return pick(active);
    if (e.key === "Home") return highlightOption(0);
    if (e.key === "End") return highlightOption(items.length - 1);
    if (e.key === "ArrowDown") return highlightOption((active + 1) % items.length);
    if (e.key === "ArrowUp") return highlightOption((active + items.length - 1) % items.length);
    if (Date.now() - popup.stamp > 700) popup.search = "";

    popup.search += e.key.toLowerCase();
    popup.stamp = Date.now();
    const found = items.findIndex((item) => item.title.toLowerCase().startsWith(popup.search));

    if (found >= 0) highlightOption(found);
  };
}

function selectPicker(select, kind, optionInfo) {
  const title = select.getAttribute("aria-label");
  const id = (select.id || "option-" + ++pickerID) + "-trigger";
  let trigger = $(id);

  if (!trigger) {
    trigger = el("button", "picker-trigger trigger-" + kind);
    trigger.type = "button";
    trigger.id = id;

    trigger.setAttribute("aria-label", title);

    select.hidden = true;

    select.after(trigger);

    attachPicker(trigger, kind, () => ({
      title,
      selected: select.selectedIndex,
      items: Array.from(select.options, (o) => optionInfo(kind, o)),
      commit: (i) => {
        if (select.selectedIndex === i) return;

        select.selectedIndex = i;

        refresh();
        select.dispatchEvent(new Event("change", { bubbles: true }));

        if (kind === "equilibrium")
          document.querySelector(".trigger-equilibrium")?.focus({ preventScroll: true });
      },
    }));
  }

  function refresh() {
    const option = select.selectedOptions[0];
    const leading = option && pickerIcon(optionInfo(kind, option));

    trigger.replaceChildren();

    if (leading) trigger.append(leading);

    const display = option?.text || "Unavailable";

    trigger.append(el("span", "picker-value", display), icon("down"));

    trigger.title = display;
    trigger.disabled = select.disabled || !option;

    trigger.setAttribute("aria-valuetext", display);
  }

  refresh();
}

function clickAway(e) {
  if (popup && !listbox.contains(e.target) && !popup.trigger.contains(e.target)) dismissPicker();
}

document.addEventListener("pointerdown", clickAway, true);
document.addEventListener("focusin", clickAway);

document.addEventListener(
  "scroll",
  (e) => {
    if (popup && e.target !== listbox) dismissPicker();
  },
  true,
);

window.addEventListener("resize", dismissPicker);
window.addEventListener("blur", dismissPicker);

export { $, el, button, icon, attachPicker, selectPicker };
