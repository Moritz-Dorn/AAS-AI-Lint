// Tab Fragen & Views: look at, change and create question sets and views.
// Changing a released file means: make a test variant test-<tag>-<file>.json
// (the released file stays as it is). Editing a released file directly is
// possible only after an explicit confirmation. Route: #editor/<path>.
import { esc, jsonView, box, errorBox } from "../ui.js";

const DOCS = "docs/writing-questions-and-views.md";

export default {
  id: "editor",
  title: "Fragen & Views",
  async render(el, ctx, params) {
    const corpus = await ctx.api("corpus", { tag: ctx.tag });
    const selected = params[0] || null;
    const loadedFiles = new Set(corpus.loaded.map((f) => f.file));
    const others = corpus.variants.filter((v) => !loadedFiles.has(v.file));
    el.innerHTML = `
      <div class="split editor">
        <aside class="card side">
          <div class="toolbar"><b>${ctx.tag ? `Tag <span class="tag">${esc(ctx.tag)}</span>` : "Release"}</b>
            <span class="spacer"></span>
            <button id="new-q" title="aus questions/question.json.template">+ Frage</button>
            <button id="new-v" title="aus views/view.json.template">+ View</button></div>
          ${section("Fragen-Sets", corpus.loaded.filter((f) => f.kind === "question"), selected)}
          ${section("Views", corpus.loaded.filter((f) => f.kind === "view"), selected)}
          ${others.length ? section("Varianten anderer Tags", others, selected, true) : ""}
          <p class="small muted">Anleitung: <span class="mono">${DOCS}</span></p>
        </aside>
        <div class="card" id="file"><p class="muted">Links eine Datei wählen.
          ${ctx.tag ? "" : "Zum Ausprobieren erst einen Tag wählen oder bei einer Datei „Variante anlegen“."}</p></div>
      </div>`;
    el.querySelector("aside").addEventListener("click", (e) => {
      const a = e.target.closest("[data-file]");
      if (a) ctx.go(`#editor/${encodeURIComponent(a.dataset.file)}`);
    });
    el.querySelector("#new-q").addEventListener("click", () => createNew(ctx, "question"));
    el.querySelector("#new-v").addEventListener("click", () => createNew(ctx, "view"));
    if (selected) {
      const info = [...corpus.loaded, ...corpus.variants].find((f) => f.file === selected) || { file: selected };
      await fileView(el.querySelector("#file"), ctx, info, corpus);
    }
  },
};

function section(title, files, selected, dim = false) {
  return `<h3>${esc(title)}</h3><ul class="files ${dim ? "dim" : ""}">${files.map((f) => `
    <li data-file="${esc(f.file)}" class="${f.file === selected ? "selected" : ""}" title="${esc(f.file)}">
      <span class="mono">${esc(f.id ?? f.name)}</span>
      ${f.tag ? `<span class="tag">${esc(f.tag)}</span>` : ""}
      ${f.tag && !f.variant_of ? `<span class="badge">neu</span>` : ""}
      ${f.problem ? `<span class="err small">defekt</span>` : ""}
    </li>`).join("") || `<li class="muted">keine</li>`}</ul>`;
}

async function createNew(ctx, kind) {
  const what = kind === "question" ? "Fragen-Set" : "View";
  const name = prompt(`Name der neuen Datei (${what}, ohne .json)` +
    (ctx.tag ? `\nWird als Variante test-${ctx.tag}-<name>.json angelegt (nur mit Tag ${ctx.tag} geladen).`
      : `\nKein Tag aktiv: wird als neue freigegebene Datei angelegt.`));
  if (!name) return;
  try {
    const res = await ctx.api.post("new", { kind, name: name.trim(), tag: ctx.tag || undefined });
    ctx.refreshStatus();
    ctx.go(`#editor/${encodeURIComponent(res.path)}`);
  } catch (e) { alert(e.message); }
}

async function fileView(el, ctx, info, corpus) {
  const file = await ctx.api("file", { path: info.file });
  let doc = null;
  try { doc = JSON.parse(file.text); } catch { /* shown as problem */ }
  const released = file.released;
  const fileTag = info.tag || null;
  const kind = info.kind || (file.path.startsWith("views/") ? "view" : "question");
  let editable = !released;

  el.innerHTML = `
    <div class="toolbar">
      <h2 class="mono">${esc(file.path)}</h2>
      ${released ? `<span class="badge">freigegeben</span>` : `<span class="tag">${esc(fileTag)}</span>
        <span class="muted small">${info.variant_of ? `Variante von ${esc(info.variant_of)}` : "nur in dieser Variante"}</span>`}
      <span class="spacer"></span>
      ${released ? `<button id="variant" class="primary">Variante anlegen</button>
                    <button id="unlock" title="die freigegebene Datei selbst ändern">Trotzdem bearbeiten</button>`
                 : `<button id="delete" class="danger">Variante löschen</button>`}
    </div>
    ${!released && fileTag !== ctx.tag ? box("info", `Diese Variante gehört zu Tag <span class="tag">${esc(fileTag)}</span>.
      Geladen wird sie nur, wenn oben Tag ${esc(fileTag)} aktiv ist. <button id="activate">Tag ${esc(fileTag)} aktivieren</button>`) : ""}
    <div class="subtabs"><button data-sub="overview" class="on">Übersicht</button><button data-sub="json">JSON</button>
      ${kind === "view" ? `<button data-sub="preview">Vorschau</button>` : ""}</div>
    <div id="sub"></div>`;

  const sub = el.querySelector("#sub");
  let text = file.text;
  let current = "overview";
  const showSub = (name) => {
    current = name;
    for (const b of el.querySelectorAll(".subtabs button")) b.classList.toggle("on", b.dataset.sub === name);
    if (name === "overview") sub.innerHTML = overview(kind, safeParse(text), corpus);
    if (name === "json") jsonEditor(sub, ctx, file.path, () => text, (t) => { text = t; }, () => editable, fileTag);
    if (name === "preview") preview(sub, ctx, safeParse(text), fileTag);
  };
  el.querySelector(".subtabs").addEventListener("click", (e) => {
    const name = e.target.dataset?.sub;
    if (name) showSub(name);
  });
  sub.addEventListener("click", (e) => {
    const v = e.target.closest("[data-view]");
    if (!v) return;
    const target = corpus.loaded.find((f) => f.kind === "view" && f.id === v.dataset.view);
    if (target) ctx.go(`#editor/${encodeURIComponent(target.file)}`);
  });
  showSub(doc ? "overview" : "json");

  el.querySelector("#activate")?.addEventListener("click", () => ctx.setTag(fileTag));
  el.querySelector("#variant")?.addEventListener("click", async () => {
    let tag = ctx.tag;
    if (!tag) {
      tag = prompt("Tag für die Variante (Buchstaben, Ziffern, _), z. B. scale:");
      if (!tag) return;
    }
    try {
      const res = await ctx.api.post("variant", { path: file.path, tag: tag.trim() });
      if (tag !== ctx.tag) ctx.setTag(tag.trim(), false);
      ctx.go(`#editor/${encodeURIComponent(res.path)}`);
    } catch (e) { alert(e.message); }
  });
  el.querySelector("#unlock")?.addEventListener("click", () => {
    if (!confirm(`${file.path} ist freigegeben. Änderungen daran gelten sofort für alle Runs ohne Tag.\n\n` +
      `Zum Ausprobieren ist „Variante anlegen“ gedacht. Trotzdem die freigegebene Datei bearbeiten?`)) return;
    editable = true;
    el.querySelector("#unlock").remove();
    showSub("json");
  });
  el.querySelector("#delete")?.addEventListener("click", async () => {
    if (!confirm(`${file.path} löschen? Das lässt sich nicht rückgängig machen.`)) return;
    try {
      await ctx.api.del("file", { path: file.path });
      ctx.refreshStatus();
      ctx.go("#editor");
    } catch (e) { alert(e.message); }
  });
}

function safeParse(text) {
  try { return JSON.parse(text); } catch { return null; }
}

function overview(kind, doc, corpus) {
  if (!doc) return box("err", "Die Datei ist kein gültiges JSON. Im Reiter JSON korrigieren.");
  const head = `<div class="kv">
    <span>id</span><b class="mono">${esc(doc.id)}</b>
    <span>Titel</span><b>${esc(doc.title)}</b>
    <span>Version</span><b class="mono">${esc(doc.version)}</b>`;
  if (kind === "view") {
    return head + `<span>Elementtyp</span><b class="mono">${esc([].concat(doc.elementtype ?? []).join(", "))}</b>
      <span>Filetype</span><b class="mono">${esc(doc.Filetype)}</b></div>
      <h3>Pattern</h3>${jsonView(doc.pattern ?? null, 3)}`;
  }
  const views = new Set(corpus.loaded.filter((f) => f.kind === "view").map((f) => f.id));
  const subs = Array.isArray(doc.questions) ? doc.questions : [];
  return head + `<span>Candidate</span><b class="mono">${esc([].concat(doc.Candidate ?? []).join(", "))}</b>
      ${doc.Requires ? `<span>Requires</span><b class="mono">${esc([].concat(doc.Requires).join(", "))}</b>` : ""}
      <span>Activation</span><b class="mono">${esc(doc.Activation)}</b></div>
    <h3>Subfragen</h3>
    <table><thead><tr><th>#</th><th>Name</th><th>View</th><th>Frage</th><th>Typ</th><th>Kriterien</th></tr></thead><tbody>
    ${subs.map((sq) => {
      const [[qname, q] = ["?", {}]] = Object.entries(sq.question || {});
      return `<tr><td class="mono">${esc(sq.id)}</td><td>${esc(sq.name)}</td>
        <td>${views.has(sq.view) ? `<a href="javascript:void 0" data-view="${esc(sq.view)}" class="mono">${esc(sq.view)}</a>`
          : `<span class="mono err" title="View nicht geladen">${esc(sq.view)}</span>`}</td>
        <td class="mono">${esc(qname)}</td><td><span class="badge">${esc(q.type)}</span></td>
        <td class="small">${q.criteria && typeof q.criteria === "object" ? Object.keys(q.criteria).map(esc).join(", ") : ""}</td></tr>
        <tr class="sub-row"><td></td><td colspan="5" class="small instructions">${esc(q.instructions)}</td></tr>`;
    }).join("")}
    </tbody></table>`;
}

function jsonEditor(el, ctx, path, getText, setText, isEditable, fileTag) {
  const editable = isEditable();
  el.innerHTML = `
    ${editable ? "" : box("info", "Freigegebene Datei: nur lesen. Zum Ändern „Variante anlegen“.")}
    <textarea class="code" spellcheck="false" ${editable ? "" : "readonly"}>${esc(getText())}</textarea>
    <div class="toolbar">
      <button id="fmt" ${editable ? "" : "disabled"}>Formatieren</button>
      <button id="check">Prüfen</button>
      <button id="save" class="primary" ${editable ? "" : "disabled"}>Speichern &amp; prüfen</button>
      <span class="muted small" id="state"></span>
    </div>
    <div id="findings"></div>`;
  const ta = el.querySelector("textarea");
  const state = el.querySelector("#state");
  const findings = el.querySelector("#findings");
  const saved = getText();
  ta.addEventListener("input", () => {
    setText(ta.value);
    window.aaslintDirty = ta.value !== saved;
    state.textContent = window.aaslintDirty ? "ungespeichert" : "";
  });
  ta.addEventListener("keydown", (e) => {
    if (e.key === "Tab" && !e.shiftKey && editable) {
      e.preventDefault();
      ta.setRangeText("  ", ta.selectionStart, ta.selectionEnd, "end");
      ta.dispatchEvent(new Event("input"));
    }
    if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); el.querySelector("#save").click(); }
  });
  el.querySelector("#fmt").addEventListener("click", () => {
    try {
      ta.value = JSON.stringify(JSON.parse(ta.value), null, 2) + "\n";
      ta.dispatchEvent(new Event("input"));
    } catch (e) { findings.innerHTML = errorBox(`kein gültiges JSON: ${e.message}`); }
  });
  el.querySelector("#check").addEventListener("click", async () => {
    findings.innerHTML = `<span class="muted">prüft die gespeicherte Datei …</span>`;
    try {
      showFindings(findings, await ctx.api.post("check-file", { path, tag: ctx.tag || undefined }),
        window.aaslintDirty);
    } catch (e) { findings.innerHTML = errorBox(e); }
  });
  el.querySelector("#save").addEventListener("click", async () => {
    if (!editable) return;
    findings.innerHTML = `<span class="muted">speichert …</span>`;
    try {
      const res = await ctx.api.put("file", { path, text: ta.value, allow_release: !path.split("/").pop().startsWith("test-"), tag: ctx.tag || undefined });
      window.aaslintDirty = false;
      state.textContent = "gespeichert";
      showFindings(findings, res.check, false);
      ctx.refreshStatus();
    } catch (e) { findings.innerHTML = errorBox(e); }
  });
}

function showFindings(el, res, dirty) {
  const items = res.findings || [];
  const label = { error: "Fehler", warning: "Warnung", info: "Hinweis" };
  el.innerHTML = (dirty ? box("warn", "Geprüft wurde die gespeicherte Fassung, nicht der ungespeicherte Text.") : "") +
    (items.length ? `<ul class="findings">${items.map((f) =>
      `<li class="${f.level === "error" ? "err" : f.level === "warning" ? "warn" : "muted"}"><b>${esc(label[f.level] || f.level)}</b> ${esc(f.message)}</li>`).join("")}</ul>`
      : box("ok", `Keine Befunde für diese Datei${res.tag ? ` (geprüft mit Tag ${esc(res.tag)})` : ""}.`)) +
    (res.other_findings ? `<p class="small muted">${res.other_findings} weitere Befunde in anderen Dateien (Kopfleiste „check“).</p>` : "");
}

async function preview(el, ctx, doc, fileTag) {
  const { file, element } = ctx.state;
  if (!doc?.id) { el.innerHTML = box("err", "Die Datei hat keine id."); return; }
  if (!file || !element) {
    el.innerHTML = box("info", `Für die Vorschau im Tab <a href="#model">Modell</a> eine AAS-Datei und ein Element wählen.`);
    return;
  }
  el.innerHTML = `<p class="small muted">Gespeicherte Fassung von <span class="mono">${esc(doc.id)}</span> für
    <span class="mono">${esc(element)}</span> in <span class="mono">${esc(file)}</span>
    (aaslint view${fileTag ? ` --tag ${esc(fileTag)}` : ""})</p><div id="pv">lädt …</div>`;
  try {
    const res = await ctx.api("elements", { file, element, view: doc.id, tag: fileTag });
    el.querySelector("#pv").innerHTML = jsonView(res.state, 4);
  } catch (e) { el.querySelector("#pv").innerHTML = errorBox(e); }
}
