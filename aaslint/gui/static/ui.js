// Small UI building blocks shared by the tabs. No framework: functions that
// return HTML strings (always escaped) plus a few that wire up behaviour.

export function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

export function num(v, digits = 2) {
  return typeof v === "number" && Number.isFinite(v) ? v.toFixed(digits) : "–";
}

// Horizontal bar 0..1 with the number next to it.
export function bar(value, { cls = "", label } = {}) {
  if (typeof value !== "number") return `<span class="muted">–</span>`;
  const pct = Math.max(0, Math.min(1, value)) * 100;
  return `<span class="bar ${cls}" title="${esc(num(value, 3))}">
    <span class="bar-track"><span class="bar-fill" style="width:${pct.toFixed(1)}%"></span></span>
    <span class="bar-num">${esc(label ?? num(value))}</span></span>`;
}

// Signed delta -1..1 as a bar growing left or right from the middle.
export function deltaBar(value) {
  if (typeof value !== "number") return `<span class="muted">–</span>`;
  const pct = Math.min(1, Math.abs(value)) * 50;
  const side = value >= 0 ? `left:50%` : `right:50%`;
  return `<span class="bar delta ${value > 0 ? "up" : value < 0 ? "down" : ""}">
    <span class="bar-track"><span class="bar-mid"></span>
      <span class="bar-fill" style="${side};width:${pct.toFixed(1)}%"></span></span>
    <span class="bar-num">${value > 0 ? "+" : ""}${num(value)}</span></span>`;
}

// Probabilities {label: p} as one bar per label, the largest first.
export function probBars(probabilities, chosen) {
  const entries = Object.entries(probabilities || {}).sort((a, b) => b[1] - a[1]);
  if (!entries.length) return "";
  return `<div class="probs">${entries.map(([label, p]) =>
    `<div class="prob ${label === chosen ? "chosen" : ""}"><span class="prob-label">${esc(label)}</span>${bar(p)}</div>`
  ).join("")}</div>`;
}

// Collapsible JSON tree. Objects/arrays deeper than `open` levels start closed.
export function jsonView(value, open = 2) {
  return `<div class="json">${node(value, open, 0)}</div>`;
}

function node(v, open, depth) {
  if (v === null) return `<span class="j-null">null</span>`;
  if (typeof v === "string") return `<span class="j-str">"${esc(v)}"</span>`;
  if (typeof v === "number" || typeof v === "boolean") return `<span class="j-num">${esc(v)}</span>`;
  const isArr = Array.isArray(v);
  const keys = isArr ? v.map((_, i) => i) : Object.keys(v);
  if (!keys.length) return `<span class="j-punct">${isArr ? "[]" : "{}"}</span>`;
  const items = keys.map((k) => `<div class="j-row">${isArr ? "" : `<span class="j-key">${esc(k)}</span>: `}${node(v[k], open, depth + 1)}</div>`).join("");
  const summary = isArr ? `[${keys.length}]` : `{${keys.length}}`;
  return `<details class="j-node" ${depth < open ? "open" : ""}><summary class="j-punct">${summary}</summary><div class="j-body">${items}</div></details>`;
}

export function box(kind, html) {
  return `<div class="msg msg-${kind}">${html}</div>`;
}

export function errorBox(e) {
  return box("err", esc(e?.message ?? e));
}

// Sortable, filterable table.
//   columns: [{key, label, render?(row), sort?(row) -> value, cls?}]
//   opts: {filter: (row, text) -> bool, onClick(row, tr), sortKey, sortDir, empty, rowClass(row)}
export function table(el, rows, columns, opts = {}) {
  const state = { key: opts.sortKey ?? null, dir: opts.sortDir ?? -1, text: "" };
  el.innerHTML = `${opts.filter ? `<input class="filter" type="search" placeholder="Filtern …">` : ""}
    <div class="table-wrap"><table><thead><tr>${columns.map((c) =>
      `<th data-key="${esc(c.key)}" class="${c.cls || ""} sortable">${esc(c.label)}</th>`).join("")}</tr></thead>
    <tbody></tbody></table></div><div class="table-foot muted"></div>`;
  const tbody = el.querySelector("tbody");
  const foot = el.querySelector(".table-foot");

  const draw = () => {
    let shown = rows;
    if (opts.filter && state.text) shown = shown.filter((r) => opts.filter(r, state.text.toLowerCase()));
    if (state.key) {
      const col = columns.find((c) => c.key === state.key);
      const get = col?.sort || ((r) => r[state.key]);
      shown = [...shown].sort((a, b) => cmp(get(a), get(b)) * state.dir);
    }
    tbody.innerHTML = shown.map((r, i) => `<tr data-i="${rows.indexOf(r)}" class="${opts.rowClass ? opts.rowClass(r) : ""} ${opts.onClick ? "clickable" : ""}">${columns.map((c) =>
      `<td class="${c.cls || ""}">${c.render ? c.render(r) : esc(r[c.key] ?? "–")}</td>`).join("")}</tr>`).join("");
    foot.textContent = shown.length === rows.length ? `${rows.length} Einträge` : `${shown.length} von ${rows.length}`;
    if (!rows.length) foot.textContent = opts.empty || "keine Einträge";
    for (const th of el.querySelectorAll("th")) {
      th.dataset.dir = th.dataset.key === state.key ? (state.dir > 0 ? "asc" : "desc") : "";
    }
  };
  el.querySelector("thead").addEventListener("click", (e) => {
    const key = e.target.closest("th")?.dataset.key;
    if (!key) return;
    state.dir = state.key === key ? -state.dir : -1;
    state.key = key;
    draw();
  });
  el.querySelector(".filter")?.addEventListener("input", (e) => { state.text = e.target.value; draw(); });
  if (opts.onClick) {
    tbody.addEventListener("click", (e) => {
      const tr = e.target.closest("tr");
      if (!tr) return;
      for (const other of tbody.querySelectorAll("tr.selected")) other.classList.remove("selected");
      tr.classList.add("selected");
      opts.onClick(rows[Number(tr.dataset.i)], tr);
    });
  }
  draw();
  return { redraw: draw, setRows(r) { rows = r; draw(); } };
}

function cmp(a, b) {
  const na = a === null || a === undefined, nb = b === null || b === undefined;
  if (na || nb) return na === nb ? 0 : na ? -1 : 1; // missing values sort as lowest
  if (typeof a === "number" && typeof b === "number") return a - b;
  return String(a).localeCompare(String(b), "de", { numeric: true });
}

export function shortPath(path, keep = 2) {
  if (!path) return "–";
  const parts = String(path).split("/");
  return parts.length > keep ? "…/" + parts.slice(-keep).join("/") : path;
}

export function when(iso) {
  if (!iso) return "–";
  const d = new Date(typeof iso === "number" ? iso * 1000 : iso);
  return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleString("de-DE", {
    day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}
