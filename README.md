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

Install (Python ≥ 3.11):

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e .
```

Commands at a glance:

| command | what it does | decider |
|---|---|---|
| `aaslint model.json` | lint a model, print a JSON report | with `--decider-url` |
| `aaslint model.json --run` | same, and write all artifacts to `runs/<run_id>/` | with `--decider-url` |
| `aaslint check` | validate `questions/` and `views/` | no |
| `aaslint view model.json [element [view-id]]` | list elements, list applicable views, render a view | no |
| `aaslint rescore runs/<run_id>` | re-evaluate Activation formulas on a stored run | no |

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
(the 2B model needs about 7 GB of RAM on CPU, where it runs in float32;
`--no-warmup` makes the server start faster):

```bash
pip install "strands-decider[cpu]"
strands-decider serve StrandsAgents/strands-decider-2B-qwen3.5-v1-2610 --port 8000 --device cpu --no-warmup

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

Licensed under the EUPL-1.2. See `LICENSE` for the full license text. The dataset in `data/aas-smt-semantic-quality/` keeps its own MIT license.

<!-- DATASET-README: BEGIN (aus 4b1c812, beim Merge 7c925ea verloren, noch nicht integriert) -->

An AI Linter for Asset Administration Shell (AAS) Submodels using decider models that implement the typesafe-ai API, such as Strands Decider or Laya.

## Summary

This repository contains the AAS-AI-Lint architecture that can be used to analyse AAS Submodels for Errors.
Additionaly, this repository provides a SET-OF-QESTIONS to detect a SET-OF-MODELLING-ERRORS with said the Linter.
Finally, this repository provides a dataset of positive and negative examples, extending the Dataset of [aas-smt-verification-with-llms](https://github.com/mristin/aas-smt-verification-with-llms)

The linter asks a set of typed questions per modelling error after splitting and transforming the submodel into question specific representations.

## ToC

## Architecture

%% mermaid diagram of linter architecture

## Set of Modelling Errors

The Linter can be used to detect a certain amount of modelling errors

| Check                                | What has to agree                                                                                 | The error to find                                                                                                                                                                                                          | Example from the dataset                                                                                                     | Cases (expected / unexpected) |
| ------------------------------------ | ------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- | ----------------------------- |
| `concept_description_to_value_type`  | The definition in the concept description and the XSD `valueType` of the Property                 | The value type does not fit what the concept describes. A date typed as `xs:string` or `xs:long`, a count typed as `xs:string`, a monetary amount typed as `xs:double` where exact decimals are needed.                    | Concept description "Component manufacturing date", `valueType` `xs:string` (should be `xs:date`)                            | 31 / 43                       |
| `concept_description_to_unit`        | The definition in the concept description and the `unit` in its IEC 61360 data specification      | The unit measures a different quantity than the one defined, or the right quantity at the wrong scale.                                                                                                                     | Concept description "Energy consumption during operation", unit `m` (should be `Wh` or `J`); "in millijoules" with unit `MJ` | 18 / 15                       |
| `concept_description_to_description` | The definition in the concept description and the `description` of the element that references it | The element's description does not match the definition of its concept description. It contradicts the definition, negates it, omits a defining part, overlaps only partly, or uses terms that denote a different concept. | Concept description "Waterproof enclosure length", element description "Non watertight casing length"                        | 12 / 12                       |
| `description_to_id_short`            | The `description` of the element and its `idShort`                                                | The identifier does not fit the description.                                                                                                                                                                               | Description "Suitable for indoor use", `idShort` `for_outdoor_environments`                                                  | 12 / 12                       |
| `description_to_display_name`        | The `description` of the element and its `displayName`                                            | The name shown to users in AAS tools does not fit the description.                                                                                                                                                         | Description "Suitable for indoor use", display name "For outdoor environments"                                               | 12 / 12                       |

The counts include the `all_joined_together` case of each check. The 10 `complex` cases are not labelled per check.

The three text checks (`concept_description_to_description`, `description_to_id_short`, `description_to_display_name`) share one set of eleven error categories from the source paper: syntax error, ambiguity, contextual interpretation, omission, paraphrase, partial overlap, semantic inversion, contradiction, negation mismatch, terminology mismatch, uncommon phrasing. The value type check distinguishes domain mismatch (number vs. text vs. date), imprecise string (a string where a typed value exists) and numeric precision mismatch (`float`, `double`, `decimal`). The unit check distinguishes semantic mismatch, scale mismatch and a unit named in the text that differs from the declared one.

### Question Set

### Dataset

The initial dataset lives in `data/aas-smt-semantic-quality/` and is copied unchanged from the benchmark published by Otto et al. together with their paper _"Semantic Quality of AAS Submodel Templates: Dataset and LLM-Based Validation Approach"_.

|                        |                                                                                               |
| ---------------------- | --------------------------------------------------------------------------------------------- |
| Source repository      | https://github.com/mristin/aas-smt-verification-with-llms                                     |
| Copied from commit     | `f0cf891c41e1943f1a47693a7774f4a5011054df`                                                    |
| Archived version       | Zenodo, version 1.0.0, DOI [10.5281/zenodo.19114979](https://doi.org/10.5281/zenodo.19114979) |
| License of the dataset | MIT (see `data/aas-smt-semantic-quality/LICENSE`)                                             |
| Datasheet              | `data/aas-smt-semantic-quality/DATASHEET.md` (copied from the source)                         |

The folder `experiment_data/` keeps the layout of the source:

```text
experiment_data/{check}/{expected|unexpected}/{case name}/model.json
experiment_data/complex/{mixed|real_elements}/{case name}/model.json
```

Each `model.json` is an AAS environment with one submodel element and its concept description. `expected` cases are modelled correctly. `unexpected` cases contain exactly one error of the kind named by the check. `all_joined_together` merges all cases of one check into a single environment. The `complex` cases carry several errors in one element (`mixed`) or are taken verbatim from published IDTA SMTs (`real_elements`).

<!-- DATASET-README: END -->
