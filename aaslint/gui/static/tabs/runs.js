// Tab Runs: list of stored runs (aaslint runs --json) and the detail of one run
// (#runs/<id>): results table, Activation + view state / question / answer per
// result, and "try a formula" via aaslint rescore.
import { esc, num, bar, deltaBar, table, box, errorBox, shortPath, when } from "../ui.js";
import { renderResultFile } from "../result.js";

export default {
  id: "runs",
  title: "Runs",
  render(el, ctx, params) {
    return params[0] ? detail(el, ctx, params[0]) : list(el, ctx);
  },
};

// -- list ------------------------------------------------------------------------

async function list(el, ctx) {
  el.innerHTML = `<div class="toolbar">
      <h2>Runs</h2>
      <label><input type="checkbox" id="only-tag" ${ctx.tag ? "" : "disabled"}>
        nur Tag ${ctx.tag ? `<span class="tag">${esc(ctx.tag)}</span>` : "(kein Tag aktiv)"}</label>
      <span class="spacer"></span>
      <span class="muted small" id="pick-hint">Zwei Runs anhaken zum Vergleichen</span>
      <button id="compare" disabled>Vergleichen</button>
      <button id="reload">Neu laden</button>
    </div>
    <div class="card" id="runs-table">lädt …</div>`;
  const box_ = el.querySelector("#runs-table");
  const picked = new Set();
  const cmpBtn = el.querySelector("#compare");
  const updatePick = () => {
    cmpBtn.disabled = picked.size !== 2;
    el.querySelector("#pick-hint").textContent = picked.size === 2
      ? "bereit" : `Zwei Runs anhaken zum Vergleichen (${picked.size}/2)`;
  };
  cmpBtn.addEventListener("click", () => {
    const [a, b] = [...picked];
    ctx.go(`#compare/${encodeURIComponent(a)}/${encodeURIComponent(b)}`);
  });

  const load = async () => {
    const only = el.querySelector("#only-tag").checked;
    const runs = await ctx.api("runs", only ? { tag: ctx.tag } : undefined);
    if (!runs.length) {
      box_.innerHTML = `<p class="muted">Keine Runs in runs/. Einen Run startest du im Tab
        <a href="#start">Run starten</a> oder mit <span class="mono">aaslint model.json --run</span>.</p>`;
      return;
    }
    table(box_, runs, [
      { key: "pick", label: "", render: (r) => `<input type="checkbox" class="pick" data-id="${esc(r.id)}" ${picked.has(r.id) ? "checked" : ""}>`, sort: (r) => picked.has(r.id) },
      { key: "created", label: "Zeit", render: (r) => esc(when(r.created)) },
      { key: "id", label: "Run", cls: "mono" },
      { key: "kind", label: "Art" },
      { key: "tag", label: "Tag", render: (r) => r.tag ? `<span class="tag">${esc(r.tag)}</span>` : "–" },
      { key: "corpus_id", label: "Fragen/Views", cls: "mono" },
      { key: "decider", label: "Decider", cls: "mono", render: (r) => esc(r.decider?.model || "–"), sort: (r) => r.decider?.model },
      { key: "input", label: "Input", cls: "mono", render: (r) => `<span title="${esc(r.input)}">${esc(shortPath(r.input, 1))}</span>` },
    ], {
      sortKey: "created",
      filter: (r, t) => JSON.stringify([r.id, r.tag, r.input, r.corpus_id]).toLowerCase().includes(t),
      onClick: (r) => ctx.go(`#runs/${encodeURIComponent(r.id)}`),
    });
  };
  box_.addEventListener("change", (e) => {
    if (!e.target.classList.contains("pick")) return;
    const id = e.target.dataset.id;
    if (e.target.checked) {
      if (picked.size >= 2) { e.target.checked = false; return; }
      picked.add(id);
    } else picked.delete(id);
    updatePick();
  });
  // a click on a checkbox must not open the run
  box_.addEventListener("click", (e) => {
    if (e.target.classList.contains("pick")) e.stopPropagation();
  }, true);
  const guarded = () => load().catch((e) => { box_.innerHTML = errorBox(e); });
  el.querySelector("#reload").addEventListener("click", guarded);
  el.querySelector("#only-tag").addEventListener("change", guarded);
  await guarded();
}

// -- detail ----------------------------------------------------------------------

async function detail(el, ctx, id) {
  el.innerHTML = `<p class="muted">lädt ${esc(id)} …</p>`;
  const data = await ctx.api("run", { id });
  const r = data.run;
  const variants = r.variants || [];
  el.innerHTML = `
    <div class="toolbar">
      <a href="#runs">← alle Runs</a>
      <h2 class="mono">${esc(r.id)}</h2>
      <span class="badge">${esc(data.kind)}</span>
      ${r.tag ? `<span class="tag">${esc(r.tag)}</span>` : ""}
      <span class="spacer"></span>
      <a class="button" href="#compare/${encodeURIComponent(r.id)}">mit anderem Run vergleichen</a>
    </div>
    <div class="card kv">
      <span>Zeit</span><b>${esc(when(r.created))}</b>
      <span>Fragen/Views</span><b class="mono">${esc(r.corpus_id || "–")}</b>
      <span>Decider</span><b class="mono">${esc(r.decider ? `${r.decider.model} @ ${r.decider.url}` : "ohne Decider")}</b>
      <span>Input</span><b class="mono small">${esc(r.input || "–")}</b>
      ${variants.length ? `<span>Varianten</span><b class="mono small">${variants.map(esc).join("<br>")}</b>` : ""}
      ${r.git?.commit ? `<span>Git</span><b class="mono small">${esc(r.git.commit.slice(0, 10))}${r.git.released_files_modified ? " (freigegebene Dateien geändert)" : ""}</b>` : ""}
      ${data.warnings?.length ? `<span>Warnungen</span><details><summary>${data.warnings.length}</summary><ul class="small">${data.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul></details>` : ""}
    </div>
    <div id="bench-top"></div>
    <div class="split">
      <div class="card" id="left"></div>
      <div class="card detail-pane" id="right"><p class="muted">Ein Ergebnis anklicken, um Activation, View-State, Frage und Antwort zu sehen.</p></div>
    </div>`;
  const left = el.querySelector("#left");
  const right = el.querySelector("#right");
  const open = async (row) => {
    right.innerHTML = `<p class="muted">lädt …</p>`;
    try {
      const doc = await ctx.api("run/file", { id, path: row.path });
      right.innerHTML = renderResultFile(doc);
    } catch (e) { right.innerHTML = errorBox(e); }
  };
  if (data.kind === "bench") benchView(el.querySelector("#bench-top"), left, data, open);
  else lintView(left, ctx, id, data, open);
}

function lintView(left, ctx, id, data, open) {
  const rows = data.rows;
  const qsets = [...new Set(rows.map((r) => r.question_set_id))].sort();
  left.innerHTML = `
    <div class="toolbar">
      <label>Fragen-Set <select id="qset"><option value="">alle (${rows.length})</option>
        ${qsets.map((q) => `<option value="${esc(q)}">${esc(q)} (${rows.filter((r) => r.question_set_id === q).length})</option>`).join("")}</select></label>
    </div>
    <div id="rescore"></div>
    <div id="tbl"></div>`;
  const tblEl = left.querySelector("#tbl");
  const rescoreEl = left.querySelector("#rescore");
  let current = rows;
  let rescored = null;           // {candidate: value} for the selected question set

  const columns = () => [
    { key: "question_set_id", label: "Fragen-Set", cls: "small" },
    { key: "candidate", label: "Kandidat", cls: "mono small" },
    { key: "score", label: "Score", render: (r) => bar(r.score) },
    ...(rescored ? [
      { key: "new", label: "neu", render: (r) => bar(rescored[r.candidate]), sort: (r) => rescored[r.candidate] },
      { key: "delta", label: "Δ", render: (r) => deltaBar(delta(r)), sort: delta },
    ] : []),
    { key: "error", label: "Fehler", cls: "err small", render: (r) => esc(r.error || "") },
  ];
  const delta = (r) => (typeof rescored?.[r.candidate] === "number" && typeof r.score === "number")
    ? rescored[r.candidate] - r.score : null;
  const draw = () => table(tblEl, current, columns(), {
    sortKey: rescored ? "delta" : "score",
    filter: (r, t) => `${r.candidate} ${r.question_set_id}`.toLowerCase().includes(t),
    onClick: open,
    empty: "Dieser Run hat keine gespeicherten Fragen-Läufe.",
  });

  left.querySelector("#qset").addEventListener("change", async (e) => {
    const q = e.target.value;
    current = q ? rows.filter((r) => r.question_set_id === q) : rows;
    rescored = null;
    draw();
    rescoreEl.innerHTML = q ? await rescoreForm(ctx, id, current) : "";
    if (q) bindRescore(rescoreEl, ctx, id, q, (values) => { rescored = values; draw(); });
  });
  if (qsets.length === 1) {
    left.querySelector("#qset").value = qsets[0];
    left.querySelector("#qset").dispatchEvent(new Event("change"));
  } else draw();
}

async function rescoreForm(ctx, id, rows) {
  let formula = "";
  try {
    const doc = await ctx.api("run/file", { id, path: rows[0].path });
    formula = doc.activation?.formula || "";
  } catch { /* old run: leave empty */ }
  return `<details class="rescore"><summary>Formel ausprobieren (aaslint rescore, nichts wird gespeichert)</summary>
    <div class="row"><input class="mono grow" id="formula" value="${esc(formula)}" placeholder="z. B. (#1 + #2.false) / 2">
      <button id="try">Neu bewerten</button><button id="reset">zurück</button></div>
    <div id="rescore-msg"></div></details>`;
}

function bindRescore(el, ctx, id, qset, apply) {
  const msg = el.querySelector("#rescore-msg");
  el.querySelector("#try")?.addEventListener("click", async () => {
    msg.innerHTML = `<span class="muted">rechnet …</span>`;
    try {
      const res = await ctx.api.post("rescore", { id, question_set: qset,
        activation: el.querySelector("#formula").value.trim() || undefined });
      const values = {};
      for (const r of res.results) values[r.candidate_id] = r.activation.value;
      const errors = res.results.filter((r) => r.activation.error);
      msg.innerHTML = (res.warnings.length ? box("warn", res.warnings.map(esc).join("<br>")) : "") +
        (errors.length ? box("warn", `${errors.length} Ergebnisse ohne Wert: ${esc(errors[0].activation.error)}`) : "");
      if (res.results.length) apply(values);
    } catch (e) { msg.innerHTML = errorBox(e); }
  });
  el.querySelector("#reset")?.addEventListener("click", () => { msg.innerHTML = ""; apply(null); });
}

function benchView(top, left, data, open) {
  const checks = Object.entries(data.checks || {});
  top.innerHTML = `
    ${data.benchmark_role === "test" ? box("warn", `<b>Testset</b> (role: test): Diese Zahlen sind die
      Auswertung. Varianten werden nicht danach ausgewählt, sonst passen sich die Fragen ans Testset an.`) : ""}
    <div class="card"><table class="metrics"><thead><tr><th>Check</th><th>Fragen-Set</th><th>pos</th><th>neg</th><th>fehlg.</th>
      <th>ROC-AUC</th><th>bal. acc.</th><th>Recall</th><th>FPR</th></tr></thead><tbody>
      ${checks.map(([c, m]) => `<tr><td>${esc(c)}</td><td class="small">${esc(m.question_set)}</td>
        <td>${esc(m.positives)}</td><td>${esc(m.negatives)}</td><td>${esc(m.failed)}</td>
        <td>${bar(m.roc_auc)}</td><td>${bar(m.balanced_accuracy)}</td><td>${bar(m.recall)}</td><td>${bar(m.false_positive_rate, { cls: "inverse" })}</td></tr>`).join("")}
    </tbody></table>
    ${checks.map(([c, m]) => `<details class="cats"><summary>${esc(c)}: Kategorien (Schwelle ${esc(m.threshold)})</summary>
      <table><thead><tr><th>Label/Kategorie</th><th>markiert / Fälle</th><th>mittlerer Score</th></tr></thead><tbody>
      ${Object.entries(m.categories || {}).sort().map(([k, v]) => `<tr><td class="mono small">${esc(k)}</td>
        <td>${esc(v.flagged)} / ${esc(v.cases)}</td><td>${bar(v.mean_score)}</td></tr>`).join("")}
      </tbody></table></details>`).join("")}
    </div>`;
  const several = checks.length > 1;
  table(left, data.rows, [
    ...(several ? [{ key: "check", label: "Check", cls: "small" }] : []),
    { key: "label", label: "Label", render: (r) => `<span class="${r.positive ? "lbl-pos" : "lbl-neg"}">${esc(r.label)}</span>` },
    { key: "category", label: "Kategorie", cls: "small" },
    { key: "candidate", label: "Fall", cls: "mono small" },
    { key: "score", label: "Score", render: (r) => bar(r.score) },
    { key: "error", label: "Fehler", cls: "err small", render: (r) => esc(r.error || "") },
  ], {
    sortKey: "score",
    filter: (r, t) => `${r.check} ${r.label} ${r.category} ${r.candidate}`.toLowerCase().includes(t),
    onClick: open,
  });
}
