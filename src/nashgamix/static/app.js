import { $, el, button, icon, attachPicker, selectPicker } from "./controls.js";

const code = $("code");
const dropdown = (select, kind) => selectPicker(select, kind, optionInfo);

const modes = {
  tensor: {
    support_enumeration: [
      "Support enumeration",
      "Find all equilibria, including constrained families.",
    ],
    specific_support_profile: [
      "Specific support profile",
      "Select the pure strategies played with positive probability.",
      "Q",
    ],
  },
  bimatrix: {
    no_support_restriction: [
      "No support restriction",
      "Find one equilibrium without restricting the supports.",
    ],
    support_length_upper_bound: [
      "Support length upper bound",
      "Set the maximum number of pure strategies played by each player.",
      "K",
    ],
    allowed_pure_strategies_profile: [
      "Allowed pure strategies profile",
      "All selected pure strategies must be best responses, even at zero probability.",
      "allowed",
    ],
    excluded_pure_strategies_profile: [
      "Excluded pure strategies profile",
      "Exclude the selected pure strategies. All remaining ones must be best responses.",
      "excluded",
    ],
  },
  matrix: { maximin: ["Maximin", "Find one equilibrium of this two-player zero-sum game."] },
};

let game,
  solver = "tensor",
  current,
  view = "preview",
  position = 0,
  pending = false;

let backends = [],
  mipBackends = [];

const mixedIntegerModes = new Set(["no_support_restriction", "support_length_upper_bound"]);

let original = "",
  revision = 0,
  parseTimer,
  toastTimer,
  issueLine = 0,
  docID = 0;

let sourceView = true,
  undo = [],
  redo = [],
  lastEdit = 0,
  lastSnapshot;

const dirty = () => original !== code.value;
const friendly = (e) => (e.name === "AbortError" ? "" : e.message || String(e));

function toast(text) {
  if (!text) return;

  $("toast").textContent = text;
  $("toast").hidden = false;

  clearTimeout(toastTimer);

  toastTimer = setTimeout(() => ($("toast").hidden = true), 4300);
}

function reportError(error) {
  toast(friendly(error));
}

async function request(path, data, binary = false) {
  let response;

  try {
    response = await fetch(
      "/api/" + path,
      data
        ? {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(data),
          }
        : {},
    );
  } catch {
    throw new Error("Cannot reach the local server. Restart NashGamiX and open its new address.");
  }

  if (!response.ok)
    throw new Error((await response.json()).error || "Could not complete the request.");

  return binary ? response.blob() : response.json();
}

function dialog(title, messages, actions = []) {
  const node = $("dialog");
  $("dialog-title").textContent = title;

  $("dialog-body").replaceChildren(...messages.map((text) => el("p", "", text)));

  $("actions").replaceChildren(
    ...actions.map(([label, fn, cls]) =>
      button(
        label,
        () => {
          node.close();
          fn();
        },
        cls,
      ),
    ),
  );

  $("close").onclick = () => node.close();

  node.showModal();
}

function replaceDocument(fn) {
  if (!dirty()) return fn();

  dialog(
    "Discard unsaved edits?",
    ["Save the game first if you want to keep your changes."],
    [
      ["Keep editing", () => {}],
      ["Discard and continue", fn, "primary"],
    ],
  );
}

$("help").onclick = () =>
  dialog(
    "Game editor",
    [
      'Open a UTF-8 game file, choose an example or create a new game. Use S = ({"A", "B"}, {"X", "Y"}). Double-quote labels in the payoff tables too. Each pure strategy profile needs exactly one payoff entry. Click a line error to jump to it.',
      "Choose an applicable solver and mode, then solve. Preview shows positive probabilities. Text includes all pure strategies. Checks test the returned equilibria, not completeness.",
      "Use Save game for the source and Save result for text or PDF. Choose a folder or type a full path in the file dialog. Browsers without a save picker use downloads.",
      "Ctrl+O   Open game     ·     Ctrl+S   Save game",
      "Ctrl+Enter   Solve     ·     Ctrl+Shift+S   Save result",
    ],
    [["Got it", () => {}, "primary"]],
  );

// The textarea owns text selection, IME input and the caret. Mirror only text nodes.
function cursor() {
  const before = code.value.slice(0, code.selectionStart);
  const line = before.split("\n").length;
  $("cursor").textContent = "Ln " + line + ", Col " + (before.length - before.lastIndexOf("\n"));

  $("numbers").querySelector(".active")?.classList.remove("active");
  $("numbers").children[line - 1]?.classList.add("active");
}

function syncScroll() {
  $("highlight").scrollTop = $("numbers").scrollTop = code.scrollTop;
  $("highlight").scrollLeft = code.scrollLeft;
}

function paint() {
  const text = code.value;
  const lines = text.split("\n");

  const nums = document.createDocumentFragment(),
    syntax = document.createDocumentFragment();

  const pattern = /"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|#.*|[\w.-]+(?:\/-?\d+)?|[(){}[\],:=]/g;

  lines.forEach((line, i) => {
    nums.append(el("span", i + 1 === issueLine ? "bad" : "", i + 1), "\n");

    let start = 0;

    for (const match of line.matchAll(pattern)) {
      const t = match[0];

      if (start < match.index) syntax.append(line.slice(start, match.index));

      const type = t.startsWith("#")
        ? "comment"
        : /^["']/.test(t)
          ? "quoted"
          : /^-?[\d.]/.test(t)
            ? "number"
            : /[(){}[\],:=]/.test(t)
              ? "punct"
              : "keyword";

      syntax.append(el("span", type, t));

      start = match.index + t.length;
    }

    syntax.append(line.slice(start), "\n");
  });

  $("numbers").replaceChildren(nums);
  $("highlight").replaceChildren(syntax);

  $("dirty").hidden = !dirty();
  $("undo").disabled = !undo.length;
  $("redo").disabled = !redo.length;

  cursor();
  syncScroll();
}

function snapshot() {
  return { text: code.value, start: code.selectionStart, end: code.selectionEnd };
}

function edit() {
  lastSnapshot = snapshot();
  issueLine = 0;

  paint();

  game = null;

  invalidate();

  $("validation").className = "";
  $("validation").textContent = "Checking game…";

  clearTimeout(parseTimer);

  parseTimer = setTimeout(validate, 240);
}

function restore(from, to) {
  if (!from.length) return;

  to.push(snapshot());

  const entry = from.pop();
  code.value = entry.text;

  code.setSelectionRange(entry.start, entry.end);

  lastEdit = 0;

  editorView(true);
  code.focus();
  edit();
}

code.onbeforeinput = () => (lastSnapshot = snapshot());

code.oninput = (e) => {
  if (!lastEdit || Date.now() - lastEdit > 600 || e.inputType !== "insertText") {
    undo.push(lastSnapshot);

    if (undo.length > 100) undo.shift();
  }

  redo = [];
  lastEdit = Date.now();

  edit();
};

code.onscroll = syncScroll;
code.onselect = code.onkeyup = code.onclick = cursor;
$("undo").onclick = () => restore(undo, redo);
$("redo").onclick = () => restore(redo, undo);

function editorView(source) {
  sourceView = source;
  $("code-area").hidden = !source;
  $("table").hidden = source;

  $("source-tab").setAttribute("aria-pressed", source);
  $("table-tab").setAttribute("aria-pressed", !source);

  if (source) syncScroll();
  else payoffTables();
}

$("source-tab").onclick = () => editorView(true);
$("table-tab").onclick = () => editorView(false);

function payoffTables() {
  const box = $("table");

  box.replaceChildren();

  if (!game?.tables) {
    box.textContent = game
      ? "This game is too large for a table preview."
      : "Check the game source first.";

    return;
  }

  const [rows, cols, ...others] = game.strategy_sets;

  const selectors = others.map((labels, i) => {
    const label = el("div", "slice", "Player " + (i + 3));
    const select = el("select");

    labels.forEach((s, j) => select.add(new Option(s, j)));
    label.append(select);
    box.append(label);
    select.setAttribute("aria-label", "Player " + (i + 3));
    dropdown(select, "slice");

    select.onchange = show;

    return select;
  });

  const tables = el("div");

  box.append(tables);

  function show() {
    tables.replaceChildren();

    game.tables.forEach((matrix, i) => {
      const table = el("table");
      const header = table.insertRow();

      ["P1 / P2", ...cols].forEach((s) => header.append(el("th", "", s)));

      rows.forEach((name, j) => {
        const row = table.insertRow();

        row.append(el("th", "", name));

        cols.forEach((_, k) => {
          const value = selectors.reduce((a, s) => a[s.value], matrix[j][k]);

          row.append(
            el("td", value === "0" ? "" : value.startsWith("-") ? "negative" : "positive", value),
          );
        });
      });

      tables.append(el("h3", "", "Player " + (i + 1) + " payoffs"), table);
    });
  }

  show();
}

// Keep the result tied to a single revision. Never export a stale calculation.
function invalidate() {
  revision++;
  current = null;
  position = 0;

  renderResult();
  updateRun();
}

function updateRun() {
  const cannotRun = !game || pending || (solver !== "tensor" && !$("backend").value);
  $("solve").disabled = cannotRun;
  $("solve").querySelector("span").textContent = pending ? "Solving…" : "Solve game";

  $("solve").setAttribute("aria-busy", pending);
}

function showSolvers() {
  const applicable = game?.applicable_solvers || [];

  if (!applicable.includes(solver)) solver = applicable[0] || "tensor";

  $("solvers").replaceChildren();

  for (const key of Object.keys(modes)) {
    const b = button(key[0].toUpperCase() + key.slice(1), () => {
      if (key === solver) return;

      solver = key;

      invalidate();
      showSolvers();
      $("solvers").querySelector('[aria-pressed="true"]').focus();
    });

    b.prepend(icon(key));

    b.disabled = !applicable.includes(key);

    b.title = {
      tensor: "Exact points and families for two or more players",
      bimatrix: "One equilibrium for two players",
      matrix: "One equilibrium for a two-player zero-sum game",
    }[key];

    b.setAttribute("aria-pressed", key === solver);
    $("solvers").append(b);
  }

  const menu = $("mode"),
    previous = menu.value;

  menu.replaceChildren();

  for (const [mode, [label]] of Object.entries(modes[solver])) menu.add(new Option(label, mode));

  if (Object.hasOwn(modes[solver], previous)) menu.value = previous;

  menu.disabled = !game || menu.options.length === 1;
  $("backend-wrap").hidden = solver === "tensor";

  dropdown(menu, "mode");
  parameterFields();
}

function parameterFields() {
  const mode = $("mode").value;
  const [, hint, param] = modes[solver][mode];
  const backend = $("backend");
  const previous = backend.value;
  const choices = mixedIntegerModes.has(mode) ? mipBackends : backends;

  backend.replaceChildren(
    ...choices.map((key) => new Option(key === "highs" ? "HiGHS" : key.toUpperCase(), key)),
  );

  if (choices.includes(previous)) backend.value = previous;

  dropdown(backend, "backend");

  const box = $("parameters");

  box.replaceChildren();

  $("mode-note").textContent =
    solver !== "tensor" && !$("backend").value
      ? "No numerical backend found. Install CBC or select Tensor."
      : hint;

  if (!param || !game) return;

  game.strategy_sets.forEach((labels, i) => {
    const group = el("fieldset");
    const options = el("div", "choices");

    const title =
      "Player " +
      (i + 1) +
      " · " +
      { K: "maximum support size", Q: "support", allowed: "allowed", excluded: "excluded" }[param];

    group.append(el("legend", "", title), options);

    if (param === "K") {
      const select = el("select");

      select.setAttribute("aria-label", title);
      labels.forEach((_, k) => select.add(new Option(k + 1, k + 1)));

      select.onchange = invalidate;

      options.append(select);
      dropdown(select, "limit");
    } else {
      labels.forEach((s) => {
        const b = button(s, () => {
          b.setAttribute("aria-pressed", b.getAttribute("aria-pressed") !== "true");
          invalidate();
        });

        b.setAttribute("aria-pressed", param === "allowed");
        options.append(b);
      });
    }

    box.append(group);
  });
}

$("mode").onchange = () => {
  parameterFields();
  invalidate();
};

$("backend").onchange = invalidate;

function options() {
  const mode = $("mode").value;
  const data = { text: code.value, solver, mode };

  if (solver !== "tensor") data.backend = $("backend").value;

  const param = modes[solver][mode][2];

  if (param) {
    data[param] = Array.from($("parameters").children, (group, i) => {
      if (param === "K") return Number(group.querySelector("select").value);

      const values = Array.from(
        group.querySelectorAll('[aria-pressed="true"]'),
        (b) => b.textContent,
      );

      if (param === "Q" && !values.length) {
        group.querySelector("button").focus();

        throw new Error("Select at least one pure strategy for player " + (i + 1) + ".");
      }

      return values;
    });
  }

  return data;
}

let layoutKey = "";

async function validate() {
  const before = code.value,
    documentNumber = docID;

  const status = $("validation");
  const stale = () => before !== code.value || docID !== documentNumber;

  try {
    const response = await request("parse", { text: before });

    if (stale()) return;

    game = response;
    const valid = el("strong", "", "Valid game");

    valid.prepend(icon("check"));

    status.className = "";

    status.replaceChildren(
      valid,
      el("span", "", game.strategy_sets.length + " players"),
      el("span", "", game.strategy_sets.map((row) => row.length).join(" × ") + " pure strategies"),
    );

    const key = JSON.stringify([game.strategy_sets, game.applicable_solvers]);

    if (key !== layoutKey) showSolvers();

    layoutKey = key;
  } catch (e) {
    if (stale()) return;

    game = null;
    issueLine = Number(e.message.match(/line (\d+)/i)?.[1]) || 0;
    status.className = "error";

    const line = button(e.message, () => {
      editorView(true);
      code.focus();

      const lines = code.value.split("\n");
      const start = lines.slice(0, issueLine - 1).reduce((n, s) => n + s.length + 1, 0);

      code.setSelectionRange(start, start + (lines[issueLine - 1] || "").length);

      code.scrollTop = Math.max(0, issueLine - 4) * parseFloat(getComputedStyle(code).lineHeight);

      cursor();
    });

    line.prepend(icon("warning"));
    status.replaceChildren(line);

    layoutKey = "";

    showSolvers();
    paint();
  }

  code.setAttribute("aria-invalid", !game);

  $("table-tab").disabled = !game;

  if (!sourceView) payoffTables();

  updateRun();
}

function empty(text, name = "chart") {
  const note = el("div", "empty");

  note.append(icon(name), text);
  $("result").replaceChildren(note);
}

function renderResult() {
  const box = $("result");

  box.replaceChildren();

  $("export").disabled = $("copy-result").disabled = !current;

  $("verified").replaceChildren();

  $("time").textContent = "";

  document.querySelectorAll("[data-view]").forEach((b) => {
    b.setAttribute("aria-pressed", view === b.dataset.view);

    b.disabled = !current;
  });

  if (!current)
    return empty(
      pending
        ? "Computing equilibria and checking best responses…"
        : "Solve the game to preview the result.",
    );

  const { solution, verification, elapsed_ms } = current;
  const total = solution.equilibria.length;
  $("time").textContent = Math.max(1, Math.round(elapsed_ms)).toLocaleString() + " ms";

  const tag = el(
    "span",
    "badge " + verification.status,
    { passed: "Verified", partial: "Partial check", failed: "Check failed" }[verification.status],
  );

  tag.prepend(icon(verification.status === "passed" ? "check" : "warning"));
  $("verified").append(tag);

  if (view === "plain") return box.append(el("pre", "", current.plain));

  if (view === "checks") {
    for (const check of verification.checks) {
      const line = el("div", "checkline"),
        body = el("div");

      body.append(el("strong", "", check.name + " · " + check.status), el("p", "", check.detail));
      line.append(icon(check.status === "passed" ? "check" : "warning"), body);
      box.append(line);
    }

    return;
  }

  if (!total) {
    const fixed = ["allowed_pure_strategies_profile", "excluded_pure_strategies_profile"].includes(
      solution.mode,
    );

    return empty(
      fixed
        ? "No equilibrium makes every allowed pure strategy a best response. For any equilibrium, choose No support restriction."
        : "No equilibrium satisfies these restrictions. Try another support profile or mode.",
    );
  }

  const eq = solution.equilibria[position];
  const nav = el("div", "nav");

  nav.append(
    el("strong", "", total === 1 ? "1 Nash equilibrium" : total + " Nash equilibria"),
    el("div", "spacer"),
  );

  if (total > 1) {
    const select = el("select");

    select.setAttribute("aria-label", "Equilibrium");
    solution.equilibria.forEach((e, i) => select.add(new Option(i + 1 + " / " + total, i)));

    select.value = String(position);

    select.onchange = () => {
      position = Number(select.value);

      renderResult();
    };

    for (const delta of [-1, 1]) {
      const b = button(
        "",
        () => {
          position += delta;

          renderResult();
        },
        "square",
      );

      b.setAttribute("aria-label", delta === 1 ? "Next equilibrium" : "Previous equilibrium");
      b.append(icon(delta === 1 ? "right" : "left"));

      b.disabled = position + delta < 0 || position + delta >= total;

      if (delta === 1) nav.append(select);

      nav.append(b);
    }

    dropdown(select, "equilibrium");
  }

  const players = el("div", "players");

  eq.probabilities.forEach((mixed, i) => {
    const player = el("div", "player");

    player.append(el("h3", "", "Player " + (i + 1) + " · Support"));

    for (const label of eq.support_profile[i]) {
      const v = mixed[label];
      const row = el("div", "prob");
      const argument = /^[\p{L}\p{N}_.-]+$/u.test(label) ? label : JSON.stringify(label);
      const probability = "σ[" + (i + 1) + "](" + argument + ")";

      row.append(el("span", "", probability));

      const [a, b = 1] = String(v).split("/").map(Number);

      if (Number.isFinite(a / b)) {
        const bar = el("div", "track"),
          fill = el("i");

        fill.style.width = Math.max(0, Math.min(100, (a / b) * 100)) + "%";

        bar.append(fill);
        row.append(bar);
      } else row.append(el("div", "spacer"));

      row.append(
        el(
          "strong",
          "",
          v === probability ? "Free" : typeof v === "number" ? Number(v.toPrecision(6)) : v,
        ),
      );

      player.append(row);
    }

    players.append(player);
  });

  box.append(nav, players);

  if (eq.constraints) {
    const constraints = el("div", "constraint");

    constraints.append(
      el("b", "", "Constraints:"),
      // Only replace operators outside quoted pure strategy labels.
      eq.constraints.replace(
        /"(?:[^"\\]|\\.)*"|<=|>=| & /g,
        (token) => ({ "<=": "≤", ">=": "≥", " & ": " ∧ " })[token] ?? token,
      ),
    );

    box.append(constraints);
  }
}

document.querySelectorAll("[data-view]").forEach(
  (b) =>
    (b.onclick = () => {
      view = b.dataset.view;

      renderResult();
    }),
);

async function solve() {
  if (pending) return;

  if (!game) {
    clearTimeout(parseTimer);

    await validate();
  }

  if (!game || pending) return;

  let payload;

  try {
    payload = options();
  } catch (e) {
    return toast(e.message);
  }

  const target = revision;
  pending = true;
  current = null;
  position = 0;
  view = "preview";

  renderResult();
  updateRun();

  let error;

  try {
    const response = await request("solve", payload);

    if (target === revision) current = response;
  } catch (e) {
    error = e;
  } finally {
    pending = false;

    updateRun();
    renderResult();

    if (error && target === revision) empty(error.message, "warning");
  }
}

$("solve").onclick = solve;

// Open and save through the system picker. The server never receives a local path.
async function load(text, name, preview = false) {
  docID++;

  clearTimeout(parseTimer);

  $("filename").textContent = name;
  $("filename").title = name;
  code.value = text;

  code.setSelectionRange(0, 0);

  original = code.value;
  lastSnapshot = snapshot();
  undo = [];
  redo = [];
  lastEdit = issueLine = 0;
  solver = name === "cournot-fine.game" ? "bimatrix" : "tensor";
  layoutKey = "";
  game = null;

  $("mode").replaceChildren();
  editorView(true);

  code.scrollTop = code.scrollLeft = 0;

  paint();
  invalidate();

  await validate();

  if (preview && game && !dirty()) await solve();
}

async function loadSample(name, preview = false) {
  const snapshot = revision;
  const { text } = await request("examples/" + encodeURIComponent(name));

  if (revision === snapshot) await load(text, name + ".game", preview);
}

function newGamePicker(presets) {
  $("new").onclick = () =>
    replaceDocument(() =>
      dialog(
        "New game",
        [
          "Start with a small editable game. You can rename the pure strategies and change the payoffs in Source.",
        ],
        Object.entries(presets).map(([kind, text]) => [
          kind[0].toUpperCase() + kind.slice(1),
          () => load(text, "untitled.game").catch(reportError),
        ]),
      ),
    );

  $("new").disabled = false;
}

async function openFile(file) {
  if (!file) return;
  if (file.size > 1024 * 1024) return toast("The editor accepts files up to 1 MiB.");

  const text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());

  await load(text, file.name);
}

$("open").onclick = () =>
  replaceDocument(async () => {
    if (!window.showOpenFilePicker) return $("file").click();

    try {
      const [handle] = await window.showOpenFilePicker({
        types: [{ description: "Game file", accept: { "text/plain": [".game", ".txt"] } }],
      });

      await openFile(await handle.getFile());
    } catch (e) {
      if (["SecurityError", "NotAllowedError", "NotSupportedError"].includes(e.name))
        $("file").click();
      else reportError(e);
    }
  });

$("file").onchange = () => {
  openFile($("file").files[0]).catch(reportError);

  $("file").value = "";
};

window.addEventListener("dragover", (e) => e.preventDefault());

window.addEventListener("drop", (e) => {
  e.preventDefault();

  const file = e.dataTransfer.files[0];

  if (file) replaceDocument(() => openFile(file).catch(reportError));
});

async function saveFile(name, ext, makeBlob) {
  const type = ext === "pdf" ? "application/pdf" : "text/plain";
  let handle;

  if (window.showSaveFilePicker) {
    try {
      handle = await window.showSaveFilePicker({
        suggestedName: name,
        id: ext === "game" ? "game" : "result",
        types: [{ description: ext.toUpperCase() + " file", accept: { [type]: ["." + ext] } }],
      });
    } catch (e) {
      if (!["SecurityError", "NotAllowedError", "NotSupportedError"].includes(e.name)) throw e;
    }
  }

  const blob = await makeBlob();

  if (handle) {
    const writer = await handle.createWritable();

    try {
      await writer.write(blob);
      await writer.close();
    } catch (e) {
      await writer.abort().catch(() => {});

      throw e;
    }

    toast("Saved " + handle.name);

    return handle.name;
  }

  const link = el("a");
  link.download = name;
  link.href = URL.createObjectURL(blob);

  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  toast("Download requested for " + name);

  return null;
}

const fileBase = () => $("filename").textContent.replace(/\.(game|txt)$/i, "");
const plain = (text) => new Blob([text], { type: "text/plain;charset=utf-8" });

$("save").onclick = async () => {
  const source = code.value,
    documentNumber = docID;

  try {
    const name = await saveFile(fileBase() + ".game", "game", () => plain(source));

    if (name && docID === documentNumber) {
      original = source;
      $("filename").textContent = $("filename").title = name;
      $("dirty").hidden = !dirty();
    }
  } catch (e) {
    reportError(e);
  }
};

$("export").onclick = async () => {
  const result = current;

  if (!result) return;

  const ext = $("format").value;
  $("export").disabled = true;

  try {
    await saveFile(fileBase() + "-" + result.solution.solver + "." + ext, ext, () => {
      if (ext === "txt") return plain(result.plain + "\n");

      toast("Preparing PDF…");

      return request("pdf/" + result.pdf_token, null, true);
    });
  } catch (e) {
    reportError(e);
  } finally {
    $("export").disabled = !current;
  }
};

function copy(text) {
  navigator.clipboard
    .writeText(text)
    .then(() => toast("Copied to clipboard"))
    .catch(reportError);
}

$("copy-game").onclick = () => copy(code.value);
$("copy-result").onclick = () => copy(current.plain);

window.addEventListener("beforeunload", (e) => {
  if (dirty()) {
    e.preventDefault();

    e.returnValue = "";
  }
});

document.addEventListener("keydown", (e) => {
  if (!(e.ctrlKey || e.metaKey) || $("dialog").open) return;

  const key = e.key.toLowerCase();

  if (key === "z" || key === "y") {
    if (e.target !== code) return;

    e.preventDefault();
    $(key === "y" || e.shiftKey ? "redo" : "undo").click();
  } else if (["enter", "o", "s"].includes(key)) {
    e.preventDefault();

    if (key === "enter") solve();
    else $(key === "o" ? "open" : e.shiftKey ? "export" : "save").click();
  }
});

const modeIcons = {
  support_enumeration: "layers",
  specific_support_profile: "target",
  maximin: "matrix",
  no_support_restriction: "grid",
  support_length_upper_bound: "chart",
  allowed_pure_strategies_profile: "check",
  excluded_pure_strategies_profile: "minus",
};

const examples = {
  morra: { title: "Two-finger Morra", icon: "matrix", note: "Zero-sum · 2 players · 4 × 4" },
  "three-player": {
    title: "Three-player game",
    icon: "tensor",
    note: "3 players · 2 × 2 × 2",
  },
  shapley: { title: "Shapley’s game", icon: "bimatrix", note: "2 players · 3 × 3" },
  coordination: {
    title: "Three-way coordination",
    icon: "bimatrix",
    note: "2 players · 3 × 3",
  },
  traveller: {
    title: "Traveller’s dilemma",
    icon: "bimatrix",
    note: "2 players · 5 × 5",
  },
  cournot: { title: "Cournot · coarse grid", icon: "bimatrix", note: "Step 1 · 4 × 4" },
  "cournot-fine": {
    title: "Cournot · fine grid",
    icon: "bimatrix",
    note: "Step 1/3 · 10 × 10",
  },
};

function examplePicker(keys) {
  const trigger = $("examples");

  trigger.setAttribute("aria-label", "Examples");

  attachPicker(trigger, "examples", () => ({
    title: "Example games",
    selected: dirty() ? -1 : keys.findIndex((key) => key + ".game" === $("filename").textContent),
    items: keys.map((key) => examples[key]),
    commit: (i) => replaceDocument(() => loadSample(keys[i]).catch(reportError)),
  }));
}

function optionInfo(kind, option) {
  const key = option.value,
    item = { title: option.text };

  if (kind === "mode") {
    item.icon = modeIcons[key];
    item.note = modes[solver][key][1];
  } else if (kind === "format") {
    item.file = key;
    item.note = key === "pdf" ? "Typeset equations for print" : "Editable UTF-8 output";
  } else if (kind === "backend") {
    item.icon = "cpu";

    item.note =
      key === "cbc"
        ? "Default · LP and MILP"
        : mipBackends.includes(key)
          ? "LP and MILP"
          : "LP only";
  } else if (kind === "equilibrium") {
    const eq = current.solution.equilibria[Number(key)];
    item.title = "Equilibrium " + (Number(key) + 1);

    item.note = eq.parameters.length
      ? "Constrained family"
      : eq.support_profile.every((row) => row.length === 1)
        ? "Pure equilibrium"
        : "Mixed equilibrium";
  } else if (kind === "limit") {
    item.note = key === "1" ? "Pure equilibria only" : "At most " + key + " pure strategies";
  }

  return item;
}

async function start() {
  const config = await request("config");
  backends = config.backends;
  mipBackends = config.mip_backends;

  examplePicker(config.examples);
  newGamePicker(config.presets);
  dropdown($("format"), "format");

  await loadSample("morra", true);
}

start().catch((e) => {
  $("validation").textContent = e.message;

  empty(e.message, "warning");
});
