// Runs: list of stored runs (aaslint runs --json). The run detail view
// (candidates, activation, view state / question / answer) comes in step 2.
export default {
  id: "runs",
  title: "Runs",
  async render(el, { api, esc, tag }) {
    el.innerHTML = `<div class="toolbar">
        <h2 style="margin:0">Runs</h2>
        <label><input type="checkbox" id="only-tag" ${tag ? "" : "disabled"}>
          nur Tag ${tag ? `<span class="tag">${esc(tag)}</span>` : "(kein Tag aktiv)"}</label>
        <button id="reload">Neu laden</button>
      </div>
      <div class="card" id="runs-table">lädt …</div>`;
    const box = el.querySelector("#runs-table");
    const load = async () => {
      const only = el.querySelector("#only-tag").checked;
      const runs = await api("runs" + (only ? `?tag=${encodeURIComponent(tag)}` : ""));
      if (!runs.length) {
        box.innerHTML = `<p class="muted">Keine Runs in runs/. Ein Run entsteht mit
          <span class="mono">aaslint model.json --run</span> oder
          <span class="mono">aaslint bench …</span>.</p>`;
        return;
      }
      box.innerHTML = `<table>
        <thead><tr><th>Run</th><th>Art</th><th>Tag</th><th>Fragen/Views</th>
          <th>Decider</th><th>Input</th></tr></thead>
        <tbody>${runs.map((r) => `<tr>
          <td class="mono">${esc(r.id)}</td>
          <td>${esc(r.kind)}</td>
          <td>${r.tag ? `<span class="tag">${esc(r.tag)}</span>` : "–"}</td>
          <td class="mono">${esc(r.corpus_id || "–")}</td>
          <td class="mono">${esc(r.decider?.model || "–")}</td>
          <td class="mono" title="${esc(r.input)}">${esc(shorten(r.input))}</td>
        </tr>`).join("")}</tbody></table>`;
    };
    const guarded = () => load().catch((e) => {
      box.innerHTML = `<span class="err">${esc(e.message)}</span>`;
    });
    el.querySelector("#reload").addEventListener("click", guarded);
    el.querySelector("#only-tag").addEventListener("change", guarded);
    await guarded();
  },
};

function shorten(path) {
  if (!path) return "–";
  const parts = String(path).split("/");
  return parts.length > 2 ? "…/" + parts.slice(-1)[0] : path;
}
