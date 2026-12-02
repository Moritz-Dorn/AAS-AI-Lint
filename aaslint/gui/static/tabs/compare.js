import { placeholder } from "./placeholder.js";

export default placeholder("compare", "Vergleich", 6,
  "Zwei Runs gegenüberstellen (aaslint compare).",
  ["was sich an Fragen, Formeln und Views geändert hat",
   "Score-Deltas pro Kandidat, bei Bench die Metriken nebeneinander",
   "Testset-Sperre, Freigabe nur mit Warnung"]);
