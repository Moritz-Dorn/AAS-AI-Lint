// Tab Run starten: start a lint run (aaslint <file> --run --progress …) or a
// bench run (aaslint bench …) as background job, follow its log, cancel it.
// One job at a time; the decider settings come from tab Decider.
import { esc, bar, box, errorBox } from "../ui.js";

export default {
  id: "start",
  title: "Run starten",
  async render(el, ctx) {
    const [corpus, benches, settings] = await Promise.all([
      ctx.api("corpus", { tag: ctx.tag }), ctx.api("benchmarks"), ctx.api("settings")]);
    const preset = ctx.state.lintPreset || {};
    ctx.state.lintPreset = null;
    const qsets = corpus.loaded.filter((f) => f.kind === "question");
    const d = settings.decider;
    el.innerHTML = `
      <h2>Run starten</h2>
      <div class="split start">
        <div class="card form">
          <div class="subtabs"><button data-kind="lint" class="on">Lint</button><button data-kind="bench">Bench</button></div>
          <p class="small muted">Fragen/Views: ${ctx.tag ? `Tag <span class="tag">${esc(ctx.tag)}</span> (Varianten statt Originale)` : "Release"}
            · Decider: <span class="mono">${esc(d.model)} @ ${esc(d.url)}</span> (<a href="#decider">ändern</a>)</p>
          <div id="form-lint">
            <label>AAS-Datei <input id="file" class="mono" list="start-files" value="${esc(preset.file || ctx.state.file || "")}"></label>
            <datalist id="start-files"></datalist>
            <fieldset><legend>Fragen-Sets <span class="small muted">(keins angehakt = alle)</span></legend>
              ${qsets.map((q) => `<label class="check"><input type="checkbox" name="qset" value="${esc(q.id)}"
                ${preset.question_sets?.includes(q.id) ? "checked" : ""}> <span class="mono">${esc(q.id)}</span>
                ${q.tag ? `<span class="tag">${esc(q.tag)}</span>` : ""}</label>`).join("")}
            </fieldset>
            <label>Kandidaten <span class="small muted">(Muster wie Sm.*.Coll, eins pro Zeile; leer = alle)</span>
              <textarea id="cands" class="mono" rows="2">${esc((preset.candidates || []).join("\n"))}</textarea></label>
            <label>Sprache <input id="lang" value="en" size="4"></label>
            <label class="check"><input type="checkbox" id="with-decider" checked> mit Decider
              <span class="small muted">(ohne: nur Views rendern und speichern, keine Scores)</span></label>
          </div>
          <div id="form-bench" hidden>
            <label>Benchmark <select id="bench">${benches.map((b) =>
              `<option value="${esc(b.file)}">${esc(b.id || b.file)} (role: ${esc(b.role)})</option>`).join("")}</select></label>
            <div id="bench-role"></div>
            <fieldset><legend>Checks <span class="small muted">(keiner angehakt = alle)</span></legend><div id="bench-checks"></div></fieldset>
          </div>
          <div class="toolbar"><button id="go" class="primary">Starten</button><span id="go-msg"></span></div>
        </div>
        <div class="card" id="job"></div>
      </div>`;

    ctx.api("files").then((res) => {
      el.querySelector("#start-files").innerHTML = res.files.map((f) => `<option value="${esc(f)}">`).join("");
    }).catch(() => {});

    let kind = "lint";
    el.querySelector(".subtabs").addEventListener("click", (e) => {
      if (!e.target.dataset.kind) return;
      kind = e.target.dataset.kind;
      for (const b of el.querySelectorAll(".subtabs button")) b.classList.toggle("on", b.dataset.kind === kind);
      el.querySelector("#form-lint").hidden = kind !== "lint";
      el.querySelector("#form-bench").hidden = kind !== "bench";
    });

    const benchSel = el.querySelector("#bench");
    const drawBench = () => {
      const b = benches.find((x) => x.file === benchSel.value);
      if (!b) { el.querySelector("#bench-checks").innerHTML = `<span class="muted">keine Benchmark-Dateien in benchmarks/</span>`; return; }
      el.querySelector("#bench-role").innerHTML = b.role === "test" ? box("warn", `<b>Testset.</b> Dieser Benchmark ist die
        Auswertung. Varianten nicht nach diesen Zahlen auswählen; zum Ausprobieren einen dev-Benchmark oder
        unbeschriftete Modelle nehmen.`) : "";
      el.querySelector("#bench-checks").innerHTML = Object.entries(b.checks || {}).map(([c, q]) =>
        `<label class="check"><input type="checkbox" name="check" value="${esc(c)}"> ${esc(c)}
          <span class="small muted mono">${esc(q)}</span></label>`).join("");
    };
    benchSel?.addEventListener("change", drawBench);
    drawBench();

    el.querySelector("#go").addEventListener("click", async () => {
      const msg = el.querySelector("#go-msg");
      const checked = (name) => [...el.querySelectorAll(`input[name=${name}]:checked`)].map((i) => i.value);
      const body = kind === "lint" ? {
        kind, tag: ctx.tag || undefined,
        file: el.querySelector("#file").value.trim(),
        question_sets: checked("qset"),
        candidates: el.querySelector("#cands").value.split(/[\n,]/).map((s) => s.trim()).filter(Boolean),
        lang: el.querySelector("#lang").value.trim() || undefined,
        with_decider: el.querySelector("#with-decider").checked,
      } : { kind, tag: ctx.tag || undefined, benchmark: benchSel.value, checks: checked("check") };
      msg.innerHTML = "";
      try {
        await ctx.api.post("jobs", body);
        ctx.watchJob();
      } catch (e) { msg.innerHTML = `<span class="err">${esc(e.message)}</span>`; }
    });

    const jobEl = el.querySelector("#job");
    const onJob = (e) => { if (document.body.contains(jobEl)) drawJob(jobEl, ctx, e.detail); else window.removeEventListener("aaslint:job", onJob); };
    window.addEventListener("aaslint:job", onJob);
    drawJob(jobEl, ctx, (await ctx.api("jobs/current")).job);
  },
};

function drawJob(el, ctx, job) {
  if (!job) { el.innerHTML = `<p class="muted">Noch kein Run in dieser Sitzung.</p>`; return; }
  const [i, n] = job.progress || [0, 0];
  const state = { running: "läuft", done: "fertig", failed: "fehlgeschlagen", cancelled: "abgebrochen" }[job.state];
  const secs = Math.round(((job.ended || Date.now() / 1000) - job.started));
  el.innerHTML = `
    <div class="toolbar"><h3>${esc(job.kind)} · ${esc(state)}</h3><span class="muted small">${secs} s</span>
      <span class="spacer"></span>
      ${job.state === "running" ? `<button id="cancel" class="danger">Abbrechen</button>` : ""}
      ${job.run_id ? `<a class="button primary" href="#runs/${encodeURIComponent(job.run_id)}">Ergebnis öffnen</a>` : ""}</div>
    ${n ? `<div>${bar(i / n, { label: `${i}/${n}` })}</div>` : job.state === "running" ? `<p class="muted small">startet …</p>` : ""}
    ${job.state === "failed" ? box("err", `Exitcode ${esc(job.exit_code)}. Die letzten Zeilen im Log zeigen den Grund.`) : ""}
    <details ${job.state !== "done" ? "open" : ""}><summary class="small">Befehl und Log</summary>
      <pre class="mono small">aaslint ${esc(job.args.map((a) => /\s/.test(a) ? `"${a}"` : a).join(" "))}</pre>
      <pre class="log mono small">${esc(job.log.slice(-200).join("\n")) || "(noch keine Ausgabe)"}</pre></details>`;
  const log = el.querySelector(".log");
  if (log) log.scrollTop = log.scrollHeight;
  el.querySelector("#cancel")?.addEventListener("click", async () => {
    try { await ctx.api.del("jobs/current"); ctx.watchJob(); } catch (e) { el.insertAdjacentHTML("beforeend", errorBox(e)); }
  });
}
