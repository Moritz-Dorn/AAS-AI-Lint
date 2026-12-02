import { placeholder } from "./placeholder.js";

export default placeholder("model", "Modell", 4,
  "Ein AAS-Modell öffnen und ansehen, was der Linter daraus macht.",
  ["AAS-Datei wählen, Elementbaum",
   "pro Element: welche Fragen-Sets es als Kandidat treffen, welche Views passen",
   "View als JSON-State rendern (aaslint view --json)"]);
