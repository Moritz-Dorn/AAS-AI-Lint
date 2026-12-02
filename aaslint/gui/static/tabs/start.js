import { placeholder } from "./placeholder.js";

export default placeholder("start", "Run starten", 5,
  "Lint- oder Bench-Runs starten und verfolgen.",
  ["Lint: Modell, Fragen-Sets, Kandidaten, Tag",
   "Bench: Benchmark-Datei, Checks, Tag (Hinweis bei role: test)",
   "Live-Log, Abbrechen, danach direkt zum Ergebnis"]);
