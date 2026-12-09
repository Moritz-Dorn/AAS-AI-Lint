# AAS-AI-Lint

An AI linter for Asset Administration Shell (AAS) submodels and submodel
templates. It uses small decision models ("system one" models) that implement
the TypeSafe `/v1/systemone` API, such as
[Strands Decider](https://github.com/strands-labs/strands-decider) or TypeSafe
jev.

For every known modeling error the linter asks a set of typed questions
(yes/no, choice, score) about each candidate element, after transforming the
submodel into a question-specific view. The answers are combined into a score
that says how likely the error is.

| document | contents |
| --- | --- |
| this README | architecture and usage |
| [questions.md](questions.md) | the question sets: which modeling errors they find and what each subquestion asks |
| [eval_dataset.md](eval_dataset.md) | the labelled evaluation dataset, the benchmark rules and the results |
| [docs/writing-questions-and-views.md](docs/writing-questions-and-views.md) | how to write your own questions and views |
| [docs/gui.md](docs/gui.md) | the local web interface (`aaslint gui`) |

## Architecture

The linter is built from **questions** and **views**:

- A **question** (`questions/*.json`) describes a known modeling error. It names
  the element type it applies to (`Candidate`), a list of **subquestions**, and
  an `Activation` formula that combines the subquestion answers into a score
  (e.g. `"(#1.false + #2) / 2"`).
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

`Activation` combines the answers of **all** subquestions into one score per
(question, candidate). References like `#1`, `#3.plural` or `p(#2)` stand for
the certainty or probability of an answer; every term is reported next to the
score so intermediate results stay traceable. The full reference is in
[docs/writing-questions-and-views.md](docs/writing-questions-and-views.md#activation-formulas).

### Loading models

`AasModel.load(...)` is intentionally tolerant for IDE/linter workflows.

- AAS-core verification findings are collected in `model.validation_messages`.
- Parse/verification issues do not stop navigation or view rendering.
- If `aas-core3.1` is unavailable, the model still loads and records a warning.

## Installation

Linter and local decider go into one virtual environment (Python ≥ 3.11):

```bash
python -m venv .venv
. .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -e .                  # the linter, provides the `aaslint` command
pip install "strands-decider[cpu]"  # optional: local decider, see below
```

The decider is only needed on the machine that runs it. A linter that talks to
a decider on another machine or to TypeSafe needs only `pip install -e .`.

## Usage

Commands at a glance:

| command | what it does | decider |
|---|---|---|
| `aaslint model.json` | lint a model, print a JSON report | with `--decider-url` |
| `aaslint model.json --run` | same, and write all artifacts to `runs/<run_id>/` | with `--decider-url` |
| `aaslint check` | validate `questions/` and `views/` | no |
| `aaslint view model.json [element [view-id]]` | list elements, list applicable views, render a view | no |
| `aaslint rescore runs/<run_id>` | re-evaluate Activation formulas on a stored run | no |
| `aaslint bench benchmarks/<name>.json` | apply the question sets to a labelled dataset and report metrics | with `--decider-url` |
| `aaslint runs` | list stored runs with tag, questions/views id and decider | no |
| `aaslint compare RUN_A RUN_B` | what changed between two runs and how the scores moved | no |
| `aaslint gui [--port 8765] [--open]` | local web interface on 127.0.0.1 for all of the above, see [docs/gui.md](docs/gui.md) | for runs |
| `aaslint decider-check` | ask the decider one probe question: reachable, which model, how fast | yes |
| `aaslint set-version X.Y.Z` | **release pipelines only:** set the shared version header of all questions and views | no |

All questions and views share **one version**, written as `"version"` header in
every file and recorded in every run log (`corpus_version`, plus the version of
each question set and view used). `aaslint check` reports files that differ.

**Trying a variant of a question or view** without touching the released
files: copy it to `test-<tag>-<file name>.json` next to the original, edit the
copy and add `--tag <tag>` to `aaslint`, `check`, `view`, `rescore` or `bench`.
Runs are then named `…-<tag>` and record `corpus_id` `0.1.0+test.<tag>` and the
files actually loaded; compare two runs with `aaslint compare`. Details:
[docs/writing-questions-and-views.md](docs/writing-questions-and-views.md#trying-a-variant).

> **`aaslint set-version` is meant for release pipelines, not for users.** The
> version is bumped once per release of the question and view set. When you add
> or change a question or view, keep the current version in the header (copy it
> from any other file) and do not run `set-version` yourself.

**Want to add a question or a view?** Read
[docs/writing-questions-and-views.md](docs/writing-questions-and-views.md).

### Linting a model

```bash
aaslint path/to/model.json
```

Default mode prints a JSON report to stdout. Limit a run while you prototype:

```bash
aaslint model.json --question-set enum.collection-of-alternatives \
  --candidate '*.TransformationMechanism'
```

`--question-set` and `--candidate` can be repeated; `--candidate` accepts
wildcards.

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
(installed as in [Installation](#installation); the 2B model needs about 7 GB
of RAM on CPU, where it runs in float32;
`--no-warmup` makes the server start faster). Always start it with
`--strict-window`: a state that does not fit into the model's context window is
then refused with HTTP 422 instead of being truncated without notice. The
refusal is recorded as an error for that subquestion, so a run never scores an
answer to a state the decider did not see in full.

```bash
strands-decider serve StrandsAgents/strands-decider-2B-qwen3.5-v1-2610 --port 8000 --device cpu --no-warmup --strict-window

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

### Benchmarking question sets with `bench`

A benchmark file in `benchmarks/` maps the checks of a labelled dataset to
question sets. `benchmarks/aas-smt-semantic-quality.json` maps the five checks
of the [evaluation dataset](eval_dataset.md) to the five `semantic.*` question
sets.

```bash
# coverage only, no decider: does every case yield exactly one candidate?
aaslint bench benchmarks/aas-smt-semantic-quality.json

# with a decider: metrics per check and per category
aaslint bench benchmarks/aas-smt-semantic-quality.json \
  --decider-url http://localhost:8000 [--check concept_description_to_unit]
```

Cases live at `<root>/<check>/<expected|unexpected>/<case>/model.json`; the
folder is the ground truth. Only the mapped question set is applied to a case
(the labels say nothing about the other question sets). Per check the report
gives:

- **ROC-AUC**: probability that an erroneous case scores higher than a correct
  one; independent of any threshold.
- **balanced accuracy, recall, false positive rate** at the `threshold` fixed
  in the benchmark file (default 0.5).
- per category (prefix of the case name): how many cases were flagged and
  their mean score.

All states, answers and scores are written to `runs/bench-<timestamp>/`.
The threshold and the Activation formulas are part of the definition and are
not tuned on the benchmark; the rules and all results are in
[eval_dataset.md](eval_dataset.md).

### Other options

You can override folders if needed:

```bash
aaslint path/to/model.json --questions-dir questions --views-dir views --runs-dir runs
```

Library example:

```python
from aaslint import AasModel, build_view

model = AasModel.load("path/to/submodel.json")
state = build_view(model, "Sm.Coll", "views/element-view.json")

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

Licensed under the EUPL-1.2. See `LICENSE` for the full license text. The dataset in `data/aas-smt-semantic-quality/` keeps its own MIT license (see [eval_dataset.md](eval_dataset.md#source)).
