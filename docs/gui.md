# The web interface (`aaslint gui`)

`aaslint gui` starts a small web interface on your own machine. Everything
it does is done by the command line tool: each button runs an `aaslint`
command or reads or writes a file that the CLI uses anyway. Whatever you do
in the GUI, you can repeat in the terminal, and the other way round.

```bash
aaslint gui --open          # http://127.0.0.1:8765/, run it in the project folder
aaslint gui --port 9000     # another port
```

Stop it with Ctrl+C.

## Top bar

| element | meaning |
| --- | --- |
| Version | shared version of the questions and views; with a tag `0.1.0+test.<tag>` |
| Tag | `Release` loads the released files. A tag loads the test variants `test-<tag>-*.json` instead of their originals ([Trying a variant](writing-questions-and-views.md#trying-a-variant)). The choice applies to every tab. |
| check | result of `aaslint check [--tag]` |
| Decider | the configured endpoint; after "Verbindung testen" also whether it answered |
| Run | the running or last run; links to tab *Run starten* |

## Tabs

| tab | what you do there | what runs underneath |
| --- | --- | --- |
| **Modell** | open an AAS file, browse its elements. For an element: which question sets treat it as candidate, which views apply, what a view renders (what the decider sees). "Lint für dieses Element …" opens *Run starten* prefilled. | `aaslint view FILE [ELEMENT [VIEW]] --json`, lint dry run `aaslint FILE` (no decider) |
| **Fragen & Views** | look at question sets and views (overview and JSON), create a test variant, edit and check it, create new files from the templates, delete variants, preview a view on the element chosen in *Modell* | read/write `questions/`, `views/`; `aaslint check --json [--tag]`; `aaslint view … --json` |
| **Decider** | URL, model, backend and timeout of the decider; test the connection | `.aaslint-gui.json`; `aaslint decider-check --json` |
| **Run starten** | start a lint run (file, question sets, candidate patterns, with or without decider) or a bench run (benchmark file, checks), follow progress and log, cancel | `aaslint FILE --run --progress …`, `aaslint bench …` (one run at a time) |
| **Runs** | all stored runs; for one run the results table, per result the Activation with its terms and per subquestion **view state, question and answer** side by side; bench runs with metrics and categories; "Formel ausprobieren" for lint runs | `aaslint runs --json`, files in `runs/<id>/`, `aaslint rescore` |
| **Vergleich** | two runs: what changed in questions, formulas and views, how the scores moved, both results side by side | `aaslint compare A B --json` |

"Formel ausprobieren" works on lint runs only, because `aaslint rescore`
reads `runs/<id>/questions/`. It changes nothing on disk.

## Rules the GUI keeps

- **Released files stay as they are.** Changing a released question or view
  means "Variante anlegen", which copies it to `test-<tag>-<file>.json`. You
  can edit a released file directly only after an explicit confirmation. The
  GUI never deletes released files.
- **The version header cannot be changed** in the GUI. Saving a file with a
  different `"version"` is refused, because only the release pipeline sets the
  version (`aaslint set-version`).
- **Test set:** the GUI starts bench runs on a benchmark with `"role": "test"`,
  but it shows a warning. Tab *Vergleich* refuses to compare two such runs
  unless you confirm that you only look at them and do not pick a variant from
  them ([eval_dataset.md](../eval_dataset.md)).

## Security

- The server listens on `127.0.0.1` only and answers only requests whose
  `Host` header is `127.0.0.1:<port>` or `localhost:<port>`.
- Every request that changes something must carry the header `X-Aaslint: 1`
  and a JSON body. A foreign web page open in the same browser cannot send
  such requests.
- Files are read only inside the project folder and written only in
  `questions/`, `views/` and `.aaslint-gui.json`. Paths that leave these
  folders are refused.
- `.aaslint-gui.json` is git-ignored and never stores keys or tokens: keys
  named `*key*`, `*token*`, `*secret*` or `*password*` are refused. If your
  decider needs an API key, set it in the environment (e.g.
  `TYPESAFE_API_KEY`) before you start `aaslint gui`.

## For developers

- Server: `aaslint/gui/server.py` (routes in `ROUTES`, one function per
  endpoint), background runs in `aaslint/gui/jobs.py`.
- Page: `aaslint/gui/static/`. `app.js` holds the top bar, routing
  (`#<tab>/<param>…`) and the API helper. `ui.js` has the shared building
  blocks (tables, bars, JSON tree). `result.js` renders one result. There is
  one module per tab in `tabs/`. Plain JavaScript modules, no build step.
- If the GUI needs information the CLI does not provide yet, add it to the
  CLI (usually as `--json` output) and call that. Do not compute it in the
  server.
- Tests: `tests/test_gui.py` starts the server on a free port. It also starts
  a small fake decider that speaks `/v1/systemone`, for runs with decider
  calls.
