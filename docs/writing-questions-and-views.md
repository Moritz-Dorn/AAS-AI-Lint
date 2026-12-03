# Writing questions and views

This guide is for people who want to teach the linter a new modeling error.
You only write JSON files: a **view** (what the decider sees) and a
**question** (what the decider is asked, and how the answers are combined).
No Python is needed.

- [How the pieces fit together](#how-the-pieces-fit-together)
- [The workflow](#the-workflow)
- [Views](#views)
- [Questions](#questions)
- [Activation formulas](#activation-formulas)
- [Worked example: `enum.json`](#worked-example-enumjson)
- [Versions](#versions)
- [Trying a variant](#trying-a-variant)
- [Checklist and common mistakes](#checklist-and-common-mistakes)
- [For Python developers: decider backends](#for-python-developers-decider-backends)

## How the pieces fit together

```
questions/my-error.json                         views/my-view.json
  Candidate: SubmodelElementCollection            elementtype: [SubmodelElementCollection]
  questions:                                      pattern: { "element": {...},
    #1  view: my-view   ─────────────────────────►           "children": {...} }
    #2  view: other-view                                    │
  Activation: (#1 + #2.plural) / 2                          ▼
                                       for every candidate: state (JSON)
                                                            │
                                  one decider call per subquestion
                                                            ▼
                                       answers ──► Activation ──► score
```

- A **question** names the element type it examines (`Candidate`), its
  **subquestions**, and an **Activation** formula.
- Every subquestion references one **view**. The view turns the candidate
  (and whatever context you select around it) into the JSON *state* the decider
  reads.
- The decider answers each subquestion **in its own call**, even if two
  subquestions share a view, so answers cannot influence each other.
- The Activation formula combines all answers into one score per
  (question, candidate).

## The workflow

You do not need a decider for most of the work. Iterate from cheap to
expensive:

| step | command | needs decider |
|---|---|---|
| 0. (changing an existing question) work on a copy `test-<tag>-<file>.json` | `--tag <tag>` on every command | – |
| 1. find a good example element | `aaslint view model.json` | no |
| 2. write the view, look at the state | `aaslint view model.json <element> <view-id>` | no |
| 3. write the question | `aaslint check` | no |
| 4. ask the decider for one candidate | `aaslint model.json --question-set <id> --candidate '<path>' --decider-url ...` | yes |
| 5. run all candidates and keep the result | `aaslint model.json --question-set <id> --decider-url ... --run` | yes |
| 6. tune the formula on the stored answers | `aaslint rescore runs/<run-id> --table --activation "..."` | no |

Every step can also be done in the web interface (`aaslint gui`, see
[gui.md](gui.md)). Tab *Modell* covers steps 1 and 2, *Fragen & Views* covers
step 0 and step 3, *Run starten* covers steps 4 and 5, and *Runs* covers step 6.

```bash
# 1. which elements are there?
aaslint view model.json
#   SubmodelElementCollection    PowerDriveTrainSizing.TransformationMechanism
#   ...

# 2. which views apply to this element, and what does one render?
aaslint view model.json PowerDriveTrainSizing.TransformationMechanism
aaslint view model.json PowerDriveTrainSizing.TransformationMechanism collection-children-overview

# 3. validate all questions and views
aaslint check

# 4. one candidate, one question set (wildcards are allowed in --candidate)
aaslint model.json --question-set enum.collection-of-alternatives \
  --candidate '*.TransformationMechanism' --decider-url http://localhost:8000

# 5. everything, with artifacts under runs/<run-id>/
aaslint model.json --question-set enum.collection-of-alternatives \
  --decider-url http://localhost:8000 --run

# 6. try formulas without calling the decider again
aaslint rescore runs/<run-id> --table --activation "(2 * p(#1) + #3.singular) / 3"
```

`rescore` only works while the **subquestions are unchanged**: if you edit an
instruction, a criterion or a type, the stored answers no longer belong to the
question and you need a new decider run (step 5). Changing only `Activation`
is fine.

## Views

A view lives in `views/<id>.json`; the file name must equal the `id`.
Start from `views/view.json.template`.

```json
{
  "$schema": "../schemas/view.schema.json",
  "id": "collection-children-overview",
  "title": "Collection Children Overview",
  "elementtype": ["SubmodelElementCollection"],
  "Filetype": "json",
  "pattern": {
    "element": {
      "path": "$.path",
      "idShort": "$.idShort",
      "description": "$.description"
    },
    "children": {
      "$each": "$.children",
      "map": { "idShort": "$.idShort", "modelType": "$.modelType" }
    }
  }
}
```

| key | meaning |
|---|---|
| `version` | shared version of all questions and views (see [Versions](#versions)) |
| `id` | unique name, referenced by questions |
| `title` | human-readable title |
| `elementtype` | element types the view can be applied to (see [element types](#element-types)) |
| `Filetype` | serialization of the input, currently always `json` |
| `pattern` | the shape of the state; every value is a *value spec* (below) |

### Value specs

The pattern is copied key by key; each value is resolved like this:

| spec | result |
|---|---|
| `"$.idShort"` | a field of the current element |
| `"$.children[*].idShort"` | `[*]` maps over a list: the idShort of every child |
| `"$submodel.idShort"` | start at another element: `$submodel`, `$parent` |
| `"$parent.parent.idShort"` | hops can be chained |
| `{"$each": "$.children", "map": {...}}` | one mapped object per selected element |
| `{...}` / `[...]` | nested objects and lists of specs |
| `"plain text"` | any string not starting with `$` is copied as is |
| `"$$text"` | a literal string that starts with `$` (gives `"$text"`) |

A selector that hits nothing gives `null`, it never fails.

Literal text is useful to give the decider background knowledge, for example a
guideline it should apply (see `views/collection-modeling-decision.json`).

### Fields you can select

| field | meaning |
|---|---|
| `path` | idShort path of the element, e.g. `Sm.Coll.List[0]`; a submodel without idShort is addressed by its `id`, e.g. `urn:sm_1.Voltage` |
| `idShort`, `modelType` | as in the AAS |
| `description`, `displayName` | text in the preferred language (`--lang`, default `en`), falling back to the first one |
| `cardinality` | value of the `Cardinality` qualifier (`One`, `ZeroToOne`, `ZeroToMany`, `OneToMany`) |
| `semanticId` | value of the last key of the semantic id |
| `conceptDescription` | the concept description referenced by `semanticId`, flattened: `id`, `idShort`, `description`, `displayName` and from its IEC 61360 data specification `preferredName`, `shortName`, `definition`, `unit`, `symbol`, `dataType`, `valueFormat` (texts in the preferred language); `null` if there is none |
| `children` | elements below: submodel elements, collection/list values, entity statements, annotations |
| `parent`, `submodel` | the parent element and the enclosing submodel |
| any other key | the raw AAS JSON field, e.g. `valueType`, `value`, `administration` |

### Tips for views

- Show only what the subquestion needs. Every extra field is something the
  decider may latch onto.
- Use the **same key names** as your question's instructions. If the
  instructions say `element.description`, the view must produce
  `"element": {"description": ...}`.
- Several subquestions may share a view; the state is rendered once per
  candidate and reused.

## Questions

A question lives in `questions/<anything>.json`. Start from
`questions/question.json.template` (copy it to a `.json` file, files ending in
`.template` are ignored).

```json
{
  "$schema": "../schemas/question.schema.json",
  "id": "enum.collection-of-alternatives",
  "title": "The SubmodelElementCollection should have been modeled as enum",
  "Candidate": "SubmodelElementCollection",
  "Activation": "(2 * #1 + #2.plural) / 3",
  "questions": [
    {
      "id": "1",
      "name": "children are mutually exclusive alternatives",
      "view": "collection-children-overview",
      "question": {
        "childrenarealternatives": {
          "type": "noul",
          "instructions": "...",
          "criteria": { "true": "...", "false": "..." }
        }
      }
    }
  ]
}
```

| key | meaning |
|---|---|
| `version` | shared version of all questions and views (see [Versions](#versions)) |
| `id` | unique id of the question (the modeling error) |
| `title` | one sentence describing the error |
| `Candidate` | element type to examine; every element of this type is a candidate |
| `Requires` | optional list of selectors that must yield a value, e.g. `["$.conceptDescription.unit"]`; other elements are no candidates |
| `Activation` | formula combining all subquestion answers into a score |
| `questions` | the subquestions |
| `questions[].id` | short id, referenced in the formula as `#<id>`; letters, digits and `_` |
| `questions[].name` | human-readable name |
| `questions[].view` | id of the view that produces the state |
| `questions[].question` | exactly **one** named question: `{ "<name>": { "type": ..., ... } }` |

### Subquestion types

| type | the decider returns | `criteria` |
|---|---|---|
| `noul` | probability of *yes* (0..1) | optional: `{"true": "...", "false": "..."}` |
| `choice` | one label, with a probability per label | required: `{"label": "description", ...}` |
| `score` | expected level on an ordered scale | required: a list, one entry per level from 0 |

`instructions` and criteria descriptions may be text, an object or a list.

### Tips for questions

- Refer to the state by its keys: "the children listed in `children`",
  "`element.description`".
- Use `criteria` to say what counts as yes and no; it sharpens the boundary a
  lot, especially for small decider models.
- Ask one thing per subquestion. Two aspects in one question give an answer
  that is hard to combine.
- Label names must be letters, digits and `_` so the formula can reference
  them (`enum_property`, not `enum-property`).

## Activation formulas

The formula must reference **every** subquestion; `aaslint check` reports
missing ones.

| reference | `noul` | `choice` | `score` |
|---|---|---|---|
| `#id` | certainty of *yes* | not allowed, a label is required | expected score |
| `#id.label` | `#id.true` / `#id.false` | certainty of that label (by name) | `#id.2`: certainty of level 2 |
| `p(...)` | probability instead of certainty | probability of the label | probability of the level |

**Certainty** of a label with probability `p` among `N` options is
`max(0, (N·p − 1) / (N − 1))`: 0 when the decider is no better than guessing,
1 when it is sure. For the chosen label this equals the decider's own
`confidence`. A noul counts as `N = 2`, so 50 % *yes* means certainty 0 and
anything below 50 % gives certainty 0 for *yes*.

Certainty ignores weak signals on purpose. If the decider is rarely sure (for
example with a small model), `p(...)` keeps more information.

Operators: `+ - * /`, parentheses, comparisons `< <= > >= == !=` and `and`,
`or`, `not`. A formula without a comparison yields a score; one with a
comparison yields true/false.

```text
(#1 + 2 * #2 + #3.singular) / 4            weighted average of certainties
(3 * p(#1) + 2 * (1 - p(#2))) / 5          probabilities, #2 counts against
#1 > 0.5 and #3.plural < 0.2               a yes/no decision
```

Every result lists the value of each term, so you can see which answer
decided the score:

```json
"activation": {
  "formula": "(#1 + 2 * #2) / 3",
  "terms": { "#1": {"certainty": 0.27, "p": 0.63}, "#2": {"certainty": 0.0, "p": 0.06} },
  "value": 0.09,
  "error": null
}
```

## Worked example: `enum.json`

`questions/enum.json` detects a collection of optional, mutually exclusive
children that should have been an enumeration (a property with allowed
values). In the Sizing of Power Drive Trains template,
`TransformationMechanism` is such a case: "only one application mechanism can
be selected".

1. Look at the candidate:
   `aaslint view <sizing>.json PowerDriveTrainSizing.TransformationMechanism collection-children-overview`
   shows the description and the ten `ZeroToOne` children.
2. Subquestion #1 asks with that view whether the children are alternatives;
   #2 asks whether they are repetitions of one concept (then it would rather be
   a list); #3/#4 ask about grammatical number; #5 asks for the canonical
   modeling, with the IDTA guideline included as literal text in the view.
3. `aaslint check` validates the files.
4. A run on the template plus `aaslint rescore runs/<id> --table` shows how each
   candidate scores and which term drives the score.

## Versions

All files in `questions/` and `views/` form **one set with one version**. Each
file carries it as header right after `$schema`:

```json
{
  "$schema": "../schemas/question.schema.json",
  "version": "0.1.0",
  "id": "...",
```

Every run log records it: `corpus_version` in `summary.json`, the stdout
report and the bench `report.json`, plus `question_set_version` and
`view_version` next to every result. So a score can always be traced back to
the exact questions and views that produced it.

**As a contributor you do not change the version.** A new file gets the
current version (copy the header from any other file); a changed file keeps
it. `aaslint check` fails if files carry different versions.

The version is bumped only when the question and view set is released, by the
release pipeline:

```bash
aaslint set-version 0.2.0   # release pipelines only
```

The release uses semantic versioning: a new patch version for wording fixes, a
minor version for new or changed subquestions, views or formulas, a major
version when existing results are no longer comparable.

## Trying a variant

To try a different wording, formula or view **without changing the released
files**, put a copy next to the original named `test-<tag>-<file name>`:

```bash
cp questions/cd-unit.json questions/test-scale-cd-unit.json
cp views/unit-and-concept.json views/test-scale-unit-and-concept.json   # if needed
# edit the copies; keep their id and version header
```

- Without a tag, every command uses the released files and ignores all
  `test-*` files.
- With `--tag scale`, every file that has a `test-scale-` copy is replaced by it;
  a `test-scale-` file without original adds a question or view for that tag
  only. Other tags are ignored.
- `<tag>` consists of letters, digits and `_`.
- `aaslint check` lists the tags it finds; `aaslint check --tag scale` checks
  the combined set (a variant must keep the original's `id`).

Run both and compare:

```bash
aaslint model.json --run                          # released questions
aaslint model.json --run --tag scale              # the variant
aaslint runs                                      # list runs
aaslint compare runs/<released run> runs/<…-scale>
```

Each run records its identity in `summary.json` / `report.json` under `run`:
the `tag`, a `corpus_id` (`0.1.0` for the released files, `0.1.0+test.scale`
for the variant, `+modified` / `.modified` if released files differ from git),
the file each question set and view was loaded from, and fingerprints of their
content. Run folders get the tag as suffix.

`aaslint compare` shows what changed between the two runs (instructions,
criteria, subquestions, formulas, views) and the score of every candidate in
both runs, largest changes first; for bench runs also the metrics per check
side by side.

Compare variants on **dev data**: unlabelled submodel templates or a benchmark
with `"role": "dev"`. `compare` refuses two runs of a benchmark with
`"role": "test"` (the evaluation dataset), because picking the variant with the
better test-set numbers is tuning on the test set; `--allow-test-set` overrides
this and marks the output.

When a variant is chosen, it replaces the original
(`mv questions/test-scale-cd-unit.json questions/cd-unit.json`); the release
pipeline then bumps the version.

## Checklist and common mistakes

Before you open a pull request:

- [ ] `aaslint check` reports 0 errors
- [ ] new files carry the current version header; the version itself is not bumped (that is done by the release pipeline)
- [ ] `aaslint view` on a typical candidate shows exactly what the instructions talk about
- [ ] the formula references every subquestion and is tuned with `rescore` on a real run
- [ ] a known positive and a known negative example score as expected

| symptom | cause |
|---|---|
| `unknown view 'x'` | the question's `view` must be the view's `id`, not its file path |
| `file name should match the view id` | rename `views/<file>.json` to `views/<id>.json` |
| `view ... not to Candidate ...` | the view's `elementtype` does not include the question's `Candidate` |
| `choice needs a label` | write `#3.plural`, not `#3`; indexes like `#3.1` are not allowed for choices |
| `every subquestion must appear in the formula` | add the missing `#id` (with weight 0 if you really do not want it) |
| `subquestions changed since the run` (rescore) | you edited a subquestion; make a new decider run |
| scores close to 0 everywhere | the decider is unsure; try `p(...)` or sharpen instructions/criteria |

### Element types

`AssetAdministrationShell`, `Submodel`, `SubmodelElement` (any element below a
submodel), `SubmodelElementCollection`, `SubmodelElementList`, `DataElement`
(`Property`, `MultiLanguageProperty`, `Range`, `Blob`, `File`,
`ReferenceElement`), `RelationshipElement`, `AnnotatedRelationshipElement`,
`Entity`, `BasicEventElement`, `Operation`, `Capability`.

## For Python developers: decider backends

The decider is always a server reached over HTTP. The built-in `systemone`
backend speaks the `/v1/systemone` protocol (strands-decider, TypeSafe). A new
backend, e.g. for an LLM via Ollama, implements two methods and registers
itself:

```python
from aaslint import Answer, register_backend

class OllamaDecider:
    def __init__(self, model: str, base_url: str, timeout: float): ...

    def ask(self, state, name: str, question: dict) -> Answer:
        # question = {"type": "noul" | "choice" | "score", "instructions": ..., "criteria": ...}
        # return e.g. Answer("choice", "plural", confidence, {"singular": 0.2, "plural": 0.8})
        ...

    def close(self) -> None: ...

register_backend("ollama", OllamaDecider)   # then: aaslint ... --decider-backend ollama
```

Raise `aaslint.DeciderUnavailable` when the server cannot be reached; the run
then stops instead of failing every single call. See `aaslint/decider.py`.
