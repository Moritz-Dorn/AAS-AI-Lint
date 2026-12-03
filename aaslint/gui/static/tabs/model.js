// Tab Modell: open an AAS file, browse its elements, see which question sets
// treat an element as candidate, which views apply and what a view renders.
// Sources: aaslint view --json, and the lint dry run (no decider) for candidates.
import { esc, jsonView, box, errorBox } from "../ui.js";

export default {
  id: "model",
  title: "Modell",
  async render(el, ctx) {
    if (!ctx.state.file) {           // new browser: fall back to the last file in the settings
      ctx.state.file = (await ctx.api("settings").catch(() => ({}))).last_file || null;
    }
    el.innerHTML = `
      <div class="toolbar">
        <h2>Modell</h2>
        <input id="file" class="grow mono" list="files" placeholder="AAS-Datei (.json) im Projektordner, Tippen filtert"
          value="${esc(ctx.state.file || "")}">
        <datalist id="files"></datalist>
        <button id="open" class="primary">Öffnen</button>
      </div>
      <div id="body">${ctx.state.file ? "" : box("info", "Eine AAS-JSON-Datei wählen, z. B. ein Template aus submodel-templates/.")}</div>`;
    ctx.api("files").then((res) => {
      el.querySelector("#files").innerHTML = res.files.map((f) => `<option value="${esc(f)}">`).join("");
    }).catch(() => {});
    const open = () => {
      const file = el.querySelector("#file").value.trim();
      if (!file) return;
      if (file !== ctx.state.file) ctx.state.element = null;
      ctx.state.file = file;
      ctx.save();
      ctx.api.put("settings", { last_file: file }).catch(() => {});
      load(el.querySelector("#body"), ctx);
    };
    el.querySelector("#open").addEventListener("click", open);
    el.querySelector("#file").addEventListener("keydown", (e) => { if (e.key === "Enter") open(); });
    if (ctx.state.file) await load(el.querySelector("#body"), ctx);
  },
};

async function load(el, ctx) {
  const file = ctx.state.file;
  el.innerHTML = `<p class="muted">lädt ${esc(file)} …</p>`;
  let elements;
  try {
    elements = (await ctx.api("elements", { file, tag: ctx.tag })).elements;
  } catch (e) { el.innerHTML = errorBox(e); return; }
  el.innerHTML = `
    <div class="split model">
      <aside class="card side tree-pane">
        <div class="toolbar"><input type="search" id="tree-filter" class="grow" placeholder="Elemente filtern">
          <label class="small"><input type="checkbox" id="only-cand"> nur Kandidaten</label></div>
        <div class="small muted" id="cand-state">Kandidaten werden ermittelt (Trockenlauf ohne Decider) …</div>
        <div id="tree"></div>
      </aside>
      <div class="card" id="element">${box("info", "Links ein Element wählen.")}</div>
    </div>`;
  const treeEl = el.querySelector("#tree");
  let candidates = {};
  const draw = () => {
    treeEl.innerHTML = renderTree(elements, candidates, ctx.state.element,
      el.querySelector("#tree-filter").value.toLowerCase(), el.querySelector("#only-cand").checked);
  };
  draw();
  el.querySelector("#tree-filter").addEventListener("input", draw);
  el.querySelector("#only-cand").addEventListener("change", draw);
  treeEl.addEventListener("click", (e) => {
    const node = e.target.closest("[data-path]");
    // a click on the row itself (triangle, padding) only opens/closes the
    // subtree; a click on the name selects the element
    if (!node || e.target === node && node.tagName === "SUMMARY") return;
    e.preventDefault();
    ctx.state.element = node.dataset.path;
    ctx.save();
    for (const s of treeEl.querySelectorAll(".selected")) s.classList.remove("selected");
    node.classList.add("selected");
    showElement(el.querySelector("#element"), ctx, elements, candidates);
  });
  ctx.api("candidates", { file, tag: ctx.tag }).then((res) => {
    candidates = res.candidates;
    const n = Object.keys(candidates).length;
    el.querySelector("#cand-state").innerHTML = `${n} Kandidaten` +
      (res.warnings?.length ? ` · <span class="warn" title="${esc(res.warnings.join("\n"))}">${res.warnings.length} Warnungen</span>` : "");
    draw();
    if (ctx.state.element) showElement(el.querySelector("#element"), ctx, elements, candidates);
  }).catch((e) => { el.querySelector("#cand-state").innerHTML = `<span class="err">${esc(e.message)}</span>`; });
  if (ctx.state.element) showElement(el.querySelector("#element"), ctx, elements, candidates);
}

// Elements arrive in depth-first order; rebuild the nesting with a stack.
function buildTree(elements) {
  const roots = [];
  const stack = [];
  for (const e of elements) {
    const node = { ...e, children: [] };
    while (stack.length && !isChild(stack[stack.length - 1].path, e.path)) stack.pop();
    (stack.length ? stack[stack.length - 1].children : roots).push(node);
    stack.push(node);
  }
  return roots;
}

function isChild(parent, path) {
  return path.startsWith(parent + ".") || path.startsWith(parent + "[");
}

const SHORT = {
  Submodel: "SM", SubmodelElementCollection: "SMC", SubmodelElementList: "SML", Property: "Prop",
  MultiLanguageProperty: "MLP", Range: "Range", File: "File", Blob: "Blob", ReferenceElement: "Ref",
  RelationshipElement: "Rel", AnnotatedRelationshipElement: "ARel", Entity: "Ent", Operation: "Op",
  Capability: "Cap", BasicEventElement: "Evt",
};

function renderTree(elements, candidates, selected, filter, onlyCand) {
  const roots = buildTree(elements);
  const visible = (n) => {
    const own = (!filter || n.path.toLowerCase().includes(filter)) && (!onlyCand || candidates[n.path]);
    const kids = n.children.map(visible).some(Boolean);
    n.visible = own;
    n.keep = own || kids;
    return n.keep;
  };
  roots.forEach(visible);
  const draw = (n, depth) => {
    if (!n.keep) return "";
    const qsets = candidates[n.path] || [];
    const label = `<span class="t-type">${esc(SHORT[n.model_type] || n.model_type)}</span>
      <span class="${n.visible ? "" : "muted"}">${esc(n.id_short ?? n.path.split(/[.]/).pop())}</span>
      ${qsets.length ? `<span class="cand" title="${esc(qsets.map((q) => q.question_set_id).join("\n"))}">${qsets.length}</span>` : ""}`;
    const cls = `t-node ${n.path === selected ? "selected" : ""}`;
    if (!n.children.length) return `<div class="${cls} leaf" data-path="${esc(n.path)}">${label}</div>`;
    const open = depth < 1 || filter || onlyCand || (selected && isChild(n.path, selected));
    return `<details ${open ? "open" : ""}><summary class="${cls}" data-path="${esc(n.path)}">${label}</summary>
      <div class="t-children">${n.children.map((c) => draw(c, depth + 1)).join("")}</div></details>`;
  };
  return roots.map((r) => draw(r, 0)).join("") || `<p class="muted">keine Treffer</p>`;
}

async function showElement(el, ctx, elements, candidates) {
  const path = ctx.state.element;
  const info = elements.find((e) => e.path === path);
  if (!info) { el.innerHTML = box("info", "Links ein Element wählen."); return; }
  const qsets = candidates[path] || [];
  el.innerHTML = `
    <div class="toolbar"><h2 class="mono">${esc(path)}</h2><span class="spacer"></span>
      <button id="lint-one" ${qsets.length ? "" : "disabled"} title="Tab Run starten, vorbelegt mit diesem Element">Lint für dieses Element …</button></div>
    <div class="kv">
      <span>Typ</span><b>${esc(info.model_type)}</b>
      <span>idShort</span><b class="mono">${esc(info.id_short ?? "–")}</b>
      <span>semanticId</span><b class="mono small">${esc(info.semantic_id ?? "–")}</b>
    </div>
    <h3>Fragen-Sets mit diesem Element als Kandidat</h3>
    ${qsets.length ? qsets.map((q) => `<div class="qs">
        <b class="mono">${esc(q.question_set_id)}</b>
        <ul class="small">${q.subquestions.map((s) => `<li>#${esc(s.id)} ${esc(s.name)} · Frage <span class="mono">${esc(s.question)}</span>
          · View <a href="javascript:void 0" data-view="${esc(s.view)}" class="mono">${esc(s.view)}</a></li>`).join("")}</ul></div>`).join("")
      : `<p class="muted small">keins (Candidate-Typ oder Requires passen nicht${Object.keys(candidates).length ? "" : ", oder die Kandidaten werden noch ermittelt"})</p>`}
    <h3>Passende Views</h3><div id="views" class="muted">lädt …</div>
    <div id="state"></div>`;
  el.querySelector("#lint-one").addEventListener("click", () => {
    ctx.state.lintPreset = { file: ctx.state.file, candidates: [path],
      question_sets: qsets.map((q) => q.question_set_id) };
    ctx.go("#start");
  });
  const stateEl = el.querySelector("#state");
  const render = async (viewId) => {
    stateEl.innerHTML = `<h3>View <span class="mono">${esc(viewId)}</span></h3><p class="muted">rendert …</p>`;
    try {
      const res = await ctx.api("elements", { file: ctx.state.file, element: path, view: viewId, tag: ctx.tag });
      stateEl.innerHTML = `<h3>View <span class="mono">${esc(viewId)}</span>
        <span class="small muted">aus ${esc(res.source)} · so sieht es der Decider</span></h3>${jsonView(res.state, 4)}`;
    } catch (e) { stateEl.innerHTML = errorBox(e); }
  };
  el.onclick = (e) => {           // assigned, not added: showElement runs repeatedly on el
    const v = e.target.closest("[data-view]");
    if (v) { e.preventDefault(); render(v.dataset.view); }
  };
  try {
    const res = await ctx.api("elements", { file: ctx.state.file, element: path, tag: ctx.tag });
    el.querySelector("#views").innerHTML = res.views.length ? `<ul class="small">${res.views.map((v) =>
      `<li><a href="javascript:void 0" data-view="${esc(v.id)}" class="mono">${esc(v.id)}</a> ${esc(v.title)}
        ${v.source?.startsWith("test-") ? `<span class="tag">Variante</span>` : ""}</li>`).join("")}</ul>`
      : `<span class="muted small">keine</span>`;
    el.querySelector("#views").classList.remove("muted");
  } catch (e) { el.querySelector("#views").innerHTML = errorBox(e); }
}
