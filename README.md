# AAS-AI-Lint
An AI Linter for Asset administration shell SMTS using decider models implementing the typesafe-ai api like, strands decider, clev or jev.

## Validation behavior

`AasModel.load(...)` is intentionally tolerant for IDE/linter workflows.

- AAS-core verification findings are collected in `model.validation_messages`.
- Parse/verification issues do not stop navigation or view rendering.
- If `aas-core3.1` is unavailable, the model still loads and records a warning.

## How the linter works

The linter is built from **questions** and **views**:

- A **question** (`questions/*.json`) describes a known modeling error. It names
  the element type it applies to (`Candidate`), a list of **subquestions**, and
  an `Activation` formula that combines the subquestion answers into a score
  (e.g. `"#1 + #2 > 0.5"`).
- Each subquestion references a **view** (`views/*.json`). A view transforms the
  model, starting from the examined element, into the state the decider model
  sees when it answers the subquestion.

A lint run proceeds like this:

```
 AAS file ──► load model           questions/*.json ──► load questions
                  │                                         │
                  └──────────────────┬──────────────────────┘
                                     ▼
 ┌─ for each QUESTION ───────────────────────────────────────────────────┐
 │                                                                       │
 │   select candidates  (all elements of the question's Candidate type)  │
 │                                                                       │
 │   ┌─ for each CANDIDATE ───────────────────────────────────────────┐  │
 │   │                                                                │  │
 │   │   subq #1 ──► view A ──► state A ──► decider ──► answer 1      │  │
 │   │   subq #2 ──► view B ──► state B ──► decider ──► answer 2      │  │
 │   │   subq #3 ──► view C ──► state C ──► decider ──► answer 3      │  │
 │   │   subq #4 ──► view C ──► state C ──► decider ──► answer 4      │  │
 │   │                             ▲           ▲           │          │  │
 │   │                       rendered      separate        │          │  │
 │   │                       once,         call per        │          │  │
 │   │                       reused        subq            ▼          │  │
 │   │                                        Activation(#1, #2, ...) │  │
 │   │                                                     │          │  │
 │   │                                                     ▼          │  │
 │   │                                score for (question, candidate) │  │
 │   │                                                                │  │
 │   └────────────────────────────────────────────────────────────────┘  │
 └───────────────────────────────────────────────────────────────────────┘
```

As pseudocode:

```
for each question
  candidates = all elements matching the question's Candidate type
  for each candidate
    for each subquestion
      state  = candidate rendered with the subquestion's view
      answer = decider(state, subquestion)    # one isolated call
    score = Activation(answers)                # one result per (question, candidate)
```

Design rules:

- **One decider call per subquestion.** Subquestions are never batched into a
  single call, even if they use the same view. This keeps answers independent
  of each other (no side effects between subquestions).
- **Views are rendered once per candidate.** If several subquestions (or
  questions) need the same view for the same candidate, the rendered state is
  reused. This only saves rendering work; the decider calls stay separate.
- **Results belong to (question, candidate).** Once all subquestions of a
  question are answered for a candidate, its `Activation` score can be
  computed directly.

### Activation formulas

`Activation` combines the answers of **all** subquestions of a question (every
subquestion must appear, otherwise the question is skipped with a warning):

```json
"Activation": "(#1 + 2 * #2 + #3.singular + 2 * #4.singular + 2 * #5.enum_property) / 8"
```

| reference | noul | choice | score |
|---|---|---|---|
| `#id` | certainty of *yes* | not allowed (label needed) | expected score |
| `#id.label` | `.true` / `.false` | certainty of the label (by name, no index) | `#id.2`: certainty of level 2 |
| `p(#id…)` | probability instead of certainty | probability of the label | probability of the level |

The certainty of a label with probability `p` among `N` options is
`max(0, (N·p − 1) / (N − 1))`: 0 at or below a uniform distribution, 1 if the
decider is sure. For the chosen label this equals the decider's own
`confidence`; a noul counts as `N = 2`, so 50 % yes means certainty 0.

Operators: `+ - * /`, parentheses, `< <= > >= == !=`, `and`, `or`, `not`.
The result is reported per (question, candidate) together with every term
(certainty and probability), so intermediate results stay traceable:

```json
"activation": {
  "formula": "...",
  "terms": {"#1": {"certainty": 0.27, "p": 0.63}, "#3.singular": {"certainty": 0.53, "p": 0.69}},
  "value": 0.17,
  "error": null
}
```

Current status: all steps are implemented: loading the model and questions,
selecting candidates, rendering views, asking the decider and evaluating
`Activation`.

## How to use

CLI:

```bash
aaslint path/to/model.json
```

Default mode prints a JSON report to stdout with generated candidate recommendations.

Verbose run mode writes artifacts to `runs/<run_id>/candidates/<candidate_id>/views`:

```bash
aaslint path/to/model.json --run
```

Verbose run mode additionally writes one file per (question, candidate) to
`runs/<run_id>/questions/<question_id>/<candidate_id>.json`, containing every
subquestion with its question, state and answer.

### Asking the decider

The decider is always a server the linter talks to over HTTP. Without
`--decider-url` no decider is called and the answers stay `null`.

Local [strands-decider](https://github.com/strands-labs/strands-decider)
(the 2B model needs about 4.5 GB and runs on CPU):

```bash
pip install "strands-decider[cpu]"
strands-decider serve StrandsAgents/strands-decider-2B-qwen3.5-v1-2610 --port 8000

aaslint path/to/model.json --decider-url http://localhost:8000
```

A decider on another machine only needs a different URL:

```bash
aaslint path/to/model.json --decider-url http://<server>:8000 \
  --decider-model strands-decider-12B-gemma4-v2-2611
```

TypeSafe (jev) speaks the same protocol; the API key is read from
`TYPESAFE_API_KEY`:

```bash
aaslint path/to/model.json --decider-url https://api.typesafe.ai --decider-model jev-latest
```

Options: `--decider-model` (default `strands-decider-2B-qwen3.5-v1-2610`),
`--decider-timeout` (seconds per call, default 120) and `--decider-backend`
(default `systemone`). If a single call fails, the error is recorded for that
subquestion and the run continues; if the server is not reachable at all,
`aaslint` stops with exit code 2.

Other backends (e.g. an LLM via Ollama) can be added in Python:

```python
from aaslint import Answer, register_backend

class MyDecider:
    def __init__(self, model, base_url, timeout): ...
    def ask(self, state, name, question) -> Answer: ...
    def close(self): ...

register_backend("mine", MyDecider)   # then: --decider-backend mine
```

### Prototyping Activation formulas with `rescore`

`aaslint rescore` re-evaluates the Activation formulas on a stored run
(`--run`) **without calling the decider**. It uses the current `Activation` from
`questions/`, or a formula given with `--activation`:

```bash
aaslint rescore runs/20261127-175341 --table
aaslint rescore runs/20261127-175341 --table \
  --activation "(3 * p(#1) + 2 * (1 - p(#2)) + p(#3.singular) + p(#4.singular) + 2 * p(#5.enum_property)) / 9"
```

`--table` prints the candidates ranked by score with every term as
`certainty/probability`; without it the result is JSON. If the run contains
several question sets, `--activation` needs `--question-set <id>`.

Rescoring is only valid while the subquestions are unchanged. If a
subquestion (type, instructions, criteria) differs from what was asked in the
run, that question set is skipped with a warning and needs a new decider run.

### Other options

You can override folders if needed:

```bash
aaslint path/to/model.json --questions-dir questions --views-dir views --runs-dir runs
```

Library example:

```python
from aaslint import AasModel, build_view

model = AasModel.load("path/to/submodel.json")
state = build_view(model, "Sm.Coll", "views/testfiew.json")

print(state)
print(model.validation_messages)  # tolerant diagnostics
```

Asking a decider directly:

```python
from aaslint import create_decider

decider = create_decider(model="strands-decider-2B-qwen3.5-v1-2610",
                         base_url="http://localhost:8000")
answer = decider.ask(state, "isalternative",
                     {"type": "noul", "instructions": "Are the children alternatives?"})
print(answer.value, answer.confidence)
decider.close()
```



## License

Licensed under the EUPL-1.2. See `LICENSE` for the full license text. The dataset in `data/aas-smt-semantic-quality/` keeps its own MIT license.
