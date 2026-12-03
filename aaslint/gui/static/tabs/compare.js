// Tab Vergleich: aaslint compare A B. What changed in questions/views, how the
// scores moved; a click on a row shows both results side by side.
// Route: #compare[/A[/B]].
import { esc, num, bar, deltaBar, table, box, errorBox, when } from "../ui.js";
import { renderResultFile } from "../result.js";

export default {
  id: "compare",
  title: "Vergleich",
  async render(el, ctx, params) {
    const runs = await ctx.api("runs");
    let [a, b] = params;
    if (!a) {                                  // the two newest runs of the same kind
      const newest = runs[0];
      const prev = runs.find((r) => r !== newest && r.kind === newest?.kind);
      [a, b] = [prev?.id, newest?.id];
    }
    if (a && !b) b = runs.find((r) => r.id !== a && r.kind === runs.find((x) => x.id === a)?.kind)?.id;
    const option = (r, sel) => `<option value="${esc(r.id)}" ${r.id === sel ? "selected" : ""}>${esc(r.id)} · ${esc(r.kind)}${r.tag ? ` · ${esc(r.tag)}` : ""} · ${esc(r.corpus_id || "–")}</option>`;
    el.innerHTML = `
      <div class="toolbar"><h2>Vergleich</h2>
        <label>A <select id="a">${runs.map((r) => option(r, a)).join("")}</select></label>
        <label>B <select id="b">${runs.map((r) => option(r, b)).join("")}</select></label>
        <button id="swap" title="A und B tauschen">⇄</button>
      </div>
      <div id="out">${runs.length < 2 ? box("info", "Für einen Vergleich braucht es mindestens zwei Runs.") : ""}</div>`;
    const go = () => ctx.go(`#compare/${encodeURIComponent(el.querySelector("#a").value)}/${encodeURIComponent(el.querySelector("#b").value)}`);
    el.querySelector("#a").addEventListener("change", go);
    el.querySelector("#b").addEventListener("change", go);
    el.querySelector("#swap").addEventListener("click", () => {
      const [x, y] = [el.querySelector("#a").value, el.querySelector("#b").value];
      ctx.go(`#compare/${encodeURIComponent(y)}/${encodeURIComponent(x)}`);
    });
    if (a && b && a !== b) await run(el.querySelector("#out"), ctx, a, b, false);
    else if (a && a === b) el.querySelector("#out").innerHTML = box("info", "A und B sind derselbe Run.");
  },
};

async function run(el, ctx, a, b, allow) {
  el.innerHTML = `<p class="muted">vergleicht …</p>`;
  let res;
  try {
    res = await ctx.api("compare", { a, b, allow_test_set: allow ? "1" : undefined });
  } catch (e) {
    if (/allow-test-set/.test(e.message)) {
      el.innerHTML = box("warn", `${esc(e.message)}`) + `<label class="check"><input type="checkbox" id="allow">
        trotzdem vergleichen (nur zum Ansehen, nicht zum Auswählen einer Variante)</label>`;
      el.querySelector("#allow").addEventListener("change", () => run(el, ctx, a, b, true));
    } else el.innerHTML = errorBox(e);
    return;
  }
  const head = (label, h) => `<tr><th>${label}</th><td class="mono"><a href="#runs/${encodeURIComponent(h.id)}">${esc(h.id)}</a></td>
    <td>${esc(when(h.created))}</td><td>${h.tag ? `<span class="tag">${esc(h.tag)}</span>` : "–"}</td>
    <td class="mono">${esc(h.corpus_id || "–")}</td><td class="mono small">${esc(h.decider?.model || "–")}</td></tr>`;
  const changed = Object.entries(res.changes).filter(([, lines]) => lines.length);
  el.innerHTML = `
    ${allow ? box("warn", "<b>TESTSET</b> – nur ansehen, keine Variante nach diesen Zahlen auswählen.") : ""}
    <div class="card"><table><thead><tr><th></th><th>Run</th><th>Zeit</th><th>Tag</th><th>Fragen/Views</th><th>Decider</th></tr></thead>
      <tbody>${head("A", res.a)}${head("B", res.b)}</tbody></table>
      ${res.notes.filter((n) => !/TEST SET/.test(n)).map((n) => box("warn", esc(n))).join("")}</div>
    <div class="card"><h3>Was hat sich geändert</h3>
      ${changed.length ? changed.map(([q, lines]) => `<div class="change"><b class="mono">${esc(q)}</b>
        ${lines.map((l) => changeLine(l)).join("")}</div>`).join("")
        : `<p class="muted">Fragen, Formeln und Views sind gleich. Unterschiede in den Scores kommen dann vom Decider oder vom Input.</p>`}
    </div>
    ${res.kind === "bench" ? metrics(res.metrics) : ""}
    <div class="card" id="scores"></div>
    <div class="card" id="pair"><p class="muted">Eine Zeile anklicken: A und B nebeneinander.</p></div>`;
  const pair = el.querySelector("#pair");
  table(el.querySelector("#scores"), res.scores, [
    { key: "question_set_id", label: "Fragen-Set", cls: "small" },
    { key: "candidate", label: res.kind === "bench" ? "Fall" : "Kandidat", cls: "mono small" },
    { key: "a", label: "A", render: (r) => bar(r.a) },
    { key: "b", label: "B", render: (r) => bar(r.b) },
    { key: "delta", label: "Δ", render: (r) => deltaBar(r.delta), sort: (r) => r.delta === null ? null : Math.abs(r.delta) },
  ], {
    sortKey: "delta",
    filter: (r, t) => `${r.question_set_id} ${r.candidate}`.toLowerCase().includes(t),
    onClick: async (r) => {
      pair.innerHTML = `<p class="muted">lädt …</p>`;
      const load = async (id) => {
        try {
          const path = await resultPath(ctx, id, res.kind, r);
          return path ? renderResultFile(await ctx.api("run/file", { id, path }))
            : `<p class="muted">in diesem Run nicht vorhanden</p>`;
        } catch (e) { return errorBox(e); }
      };
      const [ha, hb] = await Promise.all([load(res.a.id), load(res.b.id)]);
      pair.innerHTML = `<div class="pair"><div><h3>A</h3>${ha}</div><div><h3>B</h3>${hb}</div></div>`;
      pair.scrollIntoView({ behavior: "smooth", block: "start" });
    },
  });
}

// Stored file of one result, from the run index (file names are sanitised).
const indexes = new Map();
async function resultPath(ctx, id, kind, row) {
  if (kind === "bench") return `cases/${row.candidate}.json`;
  if (!indexes.has(id)) indexes.set(id, ctx.api("run", { id }));
  const index = await indexes.get(id);
  return index.rows.find((x) => x.question_set_id === row.question_set_id && x.candidate === row.candidate)?.path;
}

// "#1 instructions:\n      A: …\n      B: …" -> highlighted A/B block
function changeLine(line) {
  const m = line.match(/^(.*?):\n\s*A: ([\s\S]*?)\n\s*B: ([\s\S]*)$/);
  if (!m) return `<div class="small">${esc(line)}</div>`;
  const [, what, ta, tb] = m;
  let i = 0;
  while (i < ta.length && i < tb.length && ta[i] === tb[i]) i++;
  const mark = (t) => `${esc(t.slice(0, i))}<mark>${esc(t.slice(i))}</mark>`;
  return `<div class="diff"><div class="small"><b>${esc(what)}</b></div>
    <div class="diff-a mono small">A: ${mark(ta)}</div><div class="diff-b mono small">B: ${mark(tb)}</div></div>`;
}

function metrics(m) {
  const keys = [["roc_auc", "ROC-AUC"], ["balanced_accuracy", "bal. acc."], ["recall", "Recall"], ["false_positive_rate", "FPR"]];
  return `<div class="card"><h3>Metriken</h3><table><thead><tr><th>Check</th>${keys.map(([, l]) => `<th>${l} A</th><th>${l} B</th>`).join("")}</tr></thead>
    <tbody>${Object.entries(m).map(([c, v]) => `<tr><td>${esc(c)}</td>${keys.map(([k]) =>
      `<td>${esc(num(v.a?.[k]))}</td><td>${esc(num(v.b?.[k]))}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
