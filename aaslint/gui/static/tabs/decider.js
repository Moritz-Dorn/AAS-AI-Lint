// Tab Decider: where runs send their questions. Stored in .aaslint-gui.json
// (never a key or token); "Verbindung testen" = aaslint decider-check.
import { esc, box, errorBox } from "../ui.js";

export default {
  id: "decider",
  title: "Decider",
  async render(el, ctx) {
    const s = (await ctx.api("settings")).decider;
    el.innerHTML = `
      <h2>Decider</h2>
      <div class="card form">
        <label>URL <input id="url" class="mono" value="${esc(s.url)}" placeholder="http://localhost:8000"></label>
        <label>Modell <input id="model" class="mono" value="${esc(s.model)}"></label>
        <label>Backend <input id="backend" class="mono" value="${esc(s.backend)}" title="systemone = TypeSafe-/strands-Protokoll /v1/systemone"></label>
        <label>Timeout (s) <input id="timeout" type="number" min="1" step="1" value="${esc(s.timeout)}"></label>
        <div class="toolbar">
          <button id="save">Speichern</button>
          <button id="test" class="primary">Speichern &amp; Verbindung testen</button>
          <span class="muted small" id="saved"></span>
        </div>
        <div id="result"></div>
      </div>
      <div class="card small">
        <p>Die Einstellungen gelten für Runs aus dem Tab <a href="#start">Run starten</a> und landen in
          <span class="mono">.aaslint-gui.json</span> (nicht im Git). API-Keys gehören nicht hierher:
          Wer einen braucht, setzt <span class="mono">TYPESAFE_API_KEY</span> in der Umgebung, bevor
          <span class="mono">aaslint gui</span> startet.</p>
        <p>Lokaler strands-Decider auf der CPU (siehe README, Abschnitt Decider):</p>
        <pre class="mono">strands-decider serve StrandsAgents/strands-decider-2B-qwen3.5-v1-2610 --port 8000 --device cpu --no-warmup --strict-window</pre>
        <p><span class="mono">--strict-window</span> lehnt zu lange States mit HTTP 422 ab, statt sie still zu kürzen.</p>
        <p>„Verbindung testen“ stellt eine feste Ja/Nein-Probefrage
          (<span class="mono">aaslint decider-check</span>) und zeigt Antwort und Dauer.</p>
      </div>`;
    const value = (id) => el.querySelector(`#${id}`).value.trim();
    const save = async () => {
      const res = await ctx.api.put("settings", { decider: {
        url: value("url"), model: value("model"), backend: value("backend"), timeout: value("timeout") } });
      el.querySelector("#saved").textContent = "gespeichert";
      ctx.state.deciderOk = null;
      ctx.refreshStatus();
      return res;
    };
    const result = el.querySelector("#result");
    el.querySelector("#save").addEventListener("click", () => save().catch((e) => { result.innerHTML = errorBox(e); }));
    el.querySelector("#test").addEventListener("click", async () => {
      result.innerHTML = `<p class="muted">frage den Decider … (beim ersten Aufruf nach dem Start kann das dauern)</p>`;
      try {
        await save();
        const r = await ctx.api.post("decider-check");
        ctx.state.deciderOk = r.ok;
        ctx.refreshStatus();
        result.innerHTML = r.ok
          ? box("ok", `Erreichbar: <span class="mono">${esc(r.answer.model || r.model)}</span> antwortet
              p(ja) = ${esc(r.answer.value)} in ${esc(r.seconds)} s. (Probe: „Ist MaxTemperature eine Temperatur?“)`)
          : box("err", `${esc(r.error)} <span class="small">(${esc(r.seconds)} s)</span>`);
      } catch (e) {
        ctx.state.deciderOk = false;
        ctx.refreshStatus();
        result.innerHTML = errorBox(e);
      }
    });
  },
};
