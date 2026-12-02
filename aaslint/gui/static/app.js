// Shell of the GUI: top bar, tab navigation, shared context for the tabs.
// Every tab is a module in tabs/ exporting { id, title, render(el, ctx) }.
import model from "./tabs/model.js";
import editor from "./tabs/editor.js";
import decider from "./tabs/decider.js";
import start from "./tabs/start.js";
import runs from "./tabs/runs.js";
import compare from "./tabs/compare.js";

const TABS = [model, editor, decider, start, runs, compare];

export async function api(path) {
  const res = await fetch(`/api/${path}`);
  const data = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

export function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

const ctx = {
  api, esc,
  tag: localStorage.getItem("aaslint.tag") || "",
  status: null,
};

const $ = (id) => document.getElementById(id);

async function refreshStatus() {
  try {
    const st = await api("status" + (ctx.tag ? `?tag=${encodeURIComponent(ctx.tag)}` : ""));
    ctx.status = st;
    $("st-version").textContent = `Version ${st.version ?? "uneinheitlich"}` +
      (ctx.tag ? `+test.${ctx.tag}` : "");
    const sel = $("st-tag");
    const tags = Object.keys(st.tags || {}).sort();
    sel.innerHTML = `<option value="">Release</option>` + tags.map((t) =>
      `<option value="${esc(t)}">${esc(t)} (${st.tags[t]})</option>`).join("");
    sel.value = tags.includes(ctx.tag) ? ctx.tag : "";
    const check = $("st-check");
    check.textContent = st.errors ? `check: ${st.errors} Fehler` :
      st.warnings ? `check: ${st.warnings} Warnungen` : "check: ok";
    check.className = "pill " + (st.errors ? "err" : st.warnings ? "warn" : "ok");
  } catch (e) {
    // an unknown tag (variant files deleted meanwhile) falls back to release
    if (ctx.tag) { setTag(""); return; }
    $("st-check").textContent = `Status: ${e.message}`;
    $("st-check").className = "pill err";
  }
}

function setTag(tag) {
  ctx.tag = tag;
  localStorage.setItem("aaslint.tag", tag);
  refreshStatus();
  show(currentTab());
}

function currentTab() {
  const id = location.hash.slice(1);
  return TABS.find((t) => t.id === id) || runs;
}

async function show(tab) {
  for (const b of $("tabs").children) b.setAttribute("aria-selected", b.dataset.id === tab.id);
  const main = $("main");
  main.innerHTML = "";
  try {
    await tab.render(main, ctx);
  } catch (e) {
    main.innerHTML = `<div class="card error-box">${esc(e.message)}</div>`;
  }
}

function init() {
  $("tabs").innerHTML = TABS.map((t) =>
    `<button role="tab" data-id="${t.id}">${esc(t.title)}</button>`).join("");
  $("tabs").addEventListener("click", (e) => {
    const id = e.target.dataset?.id;
    if (id) location.hash = id;
  });
  $("st-tag").addEventListener("change", (e) => setTag(e.target.value));
  window.addEventListener("hashchange", () => show(currentTab()));
  refreshStatus();
  show(currentTab());
}

init();
