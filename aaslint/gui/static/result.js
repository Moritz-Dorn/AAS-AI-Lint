// Detail of one result: a stored question run (lint) or a bench case with its
// question runs. Shows the Activation with its terms and, per subquestion,
// view state | question | answer side by side.
import { esc, num, bar, probBars, jsonView } from "./ui.js";

export function renderResultFile(doc) {
  if (Array.isArray(doc.question_runs)) {           // bench case
    const head = `<div class="kv">
      <span>Check</span><b>${esc(doc.check)}</b>
      <span>Fall</span><b class="mono">${esc(doc.label)}/${esc(doc.case)}</b>
      <span>Kategorie</span><b>${esc(doc.category ?? "–")}</b>
      <span>erwartet</span><b>${doc.positive ? "Fehler (positiv)" : "kein Fehler (negativ)"}</b>
      <span>Score</span><b>${bar(doc.score)}</b>
      ${doc.error ? `<span>Fehler</span><b class="err">${esc(doc.error)}</b>` : ""}
      <span>Modell</span><b class="mono small">${esc(doc.model)}</b>
    </div>`;
    const runs = doc.question_runs.map((q) => renderQuestionRun(q)).join("");
    return head + (runs || `<p class="muted">keine Fragen-Läufe gespeichert</p>`);
  }
  return renderQuestionRun(doc);
}

export function renderQuestionRun(q) {
  const act = q.activation || null;
  const termsBySq = {};
  for (const [term, t] of Object.entries(act?.terms || {})) {
    const sid = term.match(/^#([A-Za-z0-9_]+)/)?.[1];
    (termsBySq[sid] ||= []).push([term, t]);
  }
  return `<section class="qrun">
    <header class="qrun-head">
      <div>
        <div class="muted small">${esc(q.question_set_id)}${q.question_set_version ? ` · ${esc(q.question_set_version)}` : ""}</div>
        <div class="mono">${esc(q.candidate_id)}</div>
      </div>
      <div class="score-big">${act ? bar(act.value) : `<span class="muted">keine Activation gespeichert</span>`}</div>
    </header>
    ${act ? activationBlock(act) : ""}
    <div class="sq-grid">
      <div class="sq-h">View-State</div><div class="sq-h">Frage</div><div class="sq-h">Antwort</div>
      ${(q.subquestions || []).map((sq) => subquestion(sq, termsBySq[sq.subquestion_id])).join("")}
    </div>
  </section>`;
}

function activationBlock(act) {
  const terms = Object.entries(act.terms || {});
  return `<div class="activation">
    <div class="formula mono">${esc(act.formula)}</div>
    ${act.error ? `<div class="err">${esc(act.error)}</div>` : ""}
    ${terms.length ? `<table class="terms"><thead><tr><th>Term</th><th>certainty</th><th>p</th></tr></thead><tbody>
      ${terms.map(([k, t]) => `<tr><td class="mono">${esc(k)}</td>
        <td>${"certainty" in t ? bar(t.certainty) : "value" in t ? bar(t.value) : "–"}</td>
        <td>${"p" in t ? bar(t.p, { cls: "soft" }) : "–"}</td></tr>`).join("")}
    </tbody></table>` : ""}
  </div>`;
}

function subquestion(sq, terms) {
  const [qname, question] = [sq.question_name, sq.question || {}];
  const criteria = question.criteria && typeof question.criteria === "object"
    ? `<dl class="criteria">${Object.entries(question.criteria).map(([k, v]) =>
        `<dt class="mono">${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` : "";
  const a = sq.answer;
  let answer = `<span class="muted">nicht gefragt</span>`;
  if (sq.error) answer = `<div class="err">${esc(sq.error)}</div>`;
  else if (a) {
    const main = a.type === "noul" ? `<div>p(ja) ${bar(a.value)}</div>`
      : a.type === "score" ? `<div>Erwartungswert <b>${esc(num(a.value))}</b></div>`
      : `<div>Wahl <b class="mono">${esc(a.value)}</b>${a.confidence != null ? ` · confidence ${esc(num(a.confidence))}` : ""}</div>`;
    answer = `${main}${probBars(a.probabilities, a.value)}`;
  }
  const termInfo = (terms || []).map(([k, t]) =>
    `<div class="small"><span class="mono">${esc(k)}</span> → ${"certainty" in t ? "certainty " + esc(num(t.certainty)) : "value " + esc(num(t.value))}</div>`).join("");
  return `
    <div class="sq-cell">
      <div class="sq-title"><b>#${esc(sq.subquestion_id)}</b> ${esc(sq.subquestion_name ?? "")}</div>
      <div class="muted small">View <span class="mono">${esc(sq.view_id)}</span>${sq.view_version ? ` · ${esc(sq.view_version)}` : ""}</div>
      ${sq.state !== undefined ? jsonView(sq.state, 2) : `<span class="muted small">kein State gespeichert</span>`}
    </div>
    <div class="sq-cell">
      <div><span class="mono">${esc(qname)}</span> <span class="badge">${esc(question.type ?? "?")}</span></div>
      <p class="instructions">${esc(question.instructions ?? "")}</p>
      ${criteria}
    </div>
    <div class="sq-cell">${answer}${termInfo}
      ${a?.model ? `<div class="muted small">${esc(a.model)}</div>` : ""}
    </div>`;
}
