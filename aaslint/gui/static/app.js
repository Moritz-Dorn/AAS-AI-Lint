// Shell of the GUI: top bar, tab navigation, shared context for the tabs.
// Every tab is a module in tabs/ exporting { id, title, render(el, ctx, params) }.
// Routes: #<tab>[/<param>…], e.g. #runs/20261201-101500 or #compare/A/B.
import { esc } from "./ui.js";
import model from "./tabs/model.js";
import editor from "./tabs/editor.js";
import decider from "./tabs/decider.js";
import start from "./tabs/start.js";
import runs from "./tabs/runs.js";
import compare from "./tabs/compare.js";

const TABS = [model, editor, decider, start, runs, compare];

async function call(method, path, body) {
  const init = { method, headers: {} };
  if (method !== "GET") {
    init.headers["X-Aaslint"] = "1";
    if (body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
  }
  const res = await fetch(`/api/${path}`, init);
  const data = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
  if (!res.ok) {
    const err = new Error(data.error || `HTTP ${res.status}`);
    err.status = res.status;
    throw err;
  }
  return data;
}

// GET helper with query object: api("runs", {tag: "x"})
export function api(path, query) {
  const qs = query ? "?" + new URLSearchParams(
    Object.entries(query).filter(([, v]) => v !== undefined && v !== null && v !== "")).toString() : "";
  return call("GET", path + (qs.length > 1 ? qs : ""));
}
api.post = (path, body = {}) => call("POST", path, body);
api.put = (path, body = {}) => call("PUT", path, body);
api.del = (path, query) => call("DELETE", path + (query ? "?" + new URLSearchParams(query) : ""));

// Shared, remembered across reloads: selected model file and element.
const saved = JSON.parse(localStorage.getItem("aaslint.state") || "{}");
const ctx = {
  api, esc,
  tag: localStorage.getItem("aaslint.tag") || "",
  status: null,
  state: {
    file: saved.file || null,
    element: saved.element || null,
    deciderOk: null,        // result of the last decider check in this session
    lintPreset: null,       // handed from tab Modell to tab Run starten
  },
  save() {
    localStorage.setItem("aaslint.state", JSON.stringify(
      { file: ctx.state.file, element: ctx.state.element }));
  },
  go(hash) {
    if (window.aaslintDirty && !confirm("Ungespeicherte Änderungen verwerfen?")) return;
    window.aaslintDirty = false;
    if (location.hash === hash) show(); else location.hash = hash;
  },
  refreshStatus: () => refreshStatus(),
  setTag: (tag, rerender = true) => setTag(tag, rerender),
  watchJob: () => watchJob(),
};

const $ = (id) => document.getElementById(id);

async function refreshStatus() {
  try {
    const st = await api("status", { tag: ctx.tag });
    ctx.status = st;
    $("st-version").textContent = `Version ${st.version ?? "uneinheitlich"}` +
      (ctx.tag ? `+test.${ctx.tag}` : "");
    fillTags(Object.keys(st.tags || {}).sort(), st.tags || {});
    const check = $("st-check");
    check.textContent = st.errors ? `check: ${st.errors} Fehler` :
      st.warnings ? `check: ${st.warnings} Warnungen` : "check: ok";
    check.className = "pill " + (st.errors ? "err" : st.warnings ? "warn" : "ok");
    check.title = "aaslint check" + (ctx.tag ? ` --tag ${ctx.tag}` : "") + " (Details im Tab Fragen & Views)";
  } catch (e) {
    // an unknown tag (variant files deleted meanwhile) falls back to release
    if (ctx.tag) { setTag(""); return; }
    $("st-check").textContent = `Status: ${e.message}`;
    $("st-check").className = "pill err";
  }
  refreshDecider();
}

function fillTags(tags, counts) {
  const sel = $("st-tag");
  sel.innerHTML = `<option value="">Release</option>` + tags.map((t) =>
    `<option value="${esc(t)}">${esc(t)} (${counts[t]} Datei${counts[t] === 1 ? "" : "en"})</option>`).join("");
  sel.value = tags.includes(ctx.tag) ? ctx.tag : "";
}

async function refreshDecider() {
  const el = $("st-decider");
  try {
    const s = await api("settings");
    const ok = ctx.state.deciderOk;
    el.textContent = `Decider: ${s.decider.url}` +
      (ok === true ? " · erreichbar" : ok === false ? " · nicht erreichbar" : "");
    el.className = "pill " + (ok === true ? "ok" : ok === false ? "err" : "muted");
  } catch {
    el.textContent = "Decider: ?";
  }
}

function setTag(tag, rerender = true) {
  ctx.tag = tag;
  localStorage.setItem("aaslint.tag", tag);
  refreshStatus();
  if (rerender) show();
}

// -- running job in the top bar -------------------------------------------------
let jobTimer = null;
async function watchJob() {
  clearTimeout(jobTimer);
  const el = $("st-job");
  try {
    const { job } = await api("jobs/current");
    if (!job) { el.textContent = "kein Run aktiv"; el.className = "pill muted"; return; }
    const prog = job.progress ? ` ${job.progress[0]}/${job.progress[1]}` : "";
    const label = { running: `${job.kind} läuft${prog}`, done: `${job.kind} fertig`,
      failed: `${job.kind} fehlgeschlagen`, cancelled: `${job.kind} abgebrochen` }[job.state];
    el.innerHTML = `<a href="#start">${esc(label)}</a>`;
    el.className = "pill " + ({ running: "run", done: "ok", failed: "err", cancelled: "warn" }[job.state]);
    if (job.state === "running") jobTimer = setTimeout(watchJob, 2000);
    window.dispatchEvent(new CustomEvent("aaslint:job", { detail: job }));
  } catch {
    jobTimer = setTimeout(watchJob, 5000);
  }
}

// -- routing ---------------------------------------------------------------------
function route() {
  const [id, ...params] = location.hash.slice(1).split("/").map(decodeURIComponent);
  return { tab: TABS.find((t) => t.id === id) || runs, params };
}

let renderSeq = 0;
async function show() {
  const { tab, params } = route();
  for (const b of $("tabs").children) b.setAttribute("aria-selected", b.dataset.id === tab.id);
  const main = $("main");
  const seq = ++renderSeq;
  main.innerHTML = "";
  main.dataset.tab = tab.id;
  try {
    await tab.render(main, ctx, params);
  } catch (e) {
    if (seq === renderSeq) main.innerHTML = `<div class="msg msg-err">${esc(e.message)}</div>`;
  }
}

function init() {
  $("tabs").innerHTML = TABS.map((t) =>
    `<button role="tab" data-id="${t.id}">${esc(t.title)}</button>`).join("");
  $("tabs").addEventListener("click", (e) => {
    const id = e.target.dataset?.id;
    if (id) ctx.go("#" + id);
  });
  $("st-tag").addEventListener("change", (e) => {
    if (window.aaslintDirty && !confirm("Ungespeicherte Änderungen verwerfen?")) {
      e.target.value = ctx.tag;
      return;
    }
    window.aaslintDirty = false;
    setTag(e.target.value);
  });
  window.addEventListener("hashchange", () => { window.aaslintDirty = false; });
  window.addEventListener("beforeunload", (e) => { if (window.aaslintDirty) e.preventDefault(); });
  window.addEventListener("hashchange", show);
  refreshStatus();
  watchJob();
  show();
}

init();
