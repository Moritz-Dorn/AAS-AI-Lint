# Evaluation dataset

The question sets of the linter are evaluated on a labelled dataset of AAS
submodel elements. This page describes the dataset, how it is used with
`aaslint bench`, the rules of the evaluation and the results so far. The
question sets themselves are described in [questions.md](questions.md).

- [Source](#source)
- [Layout](#layout)
- [Checks and error categories](#checks-and-error-categories)
- [Running the benchmark](#running-the-benchmark)
- [Metrics](#metrics)
- [Evaluation rules](#evaluation-rules)
- [Results](#results)
- [Notes on the labels](#notes-on-the-labels)

## Source

The dataset lives in `data/aas-smt-semantic-quality/` and is copied unchanged
from the benchmark published by Otto et al. together with their paper
_"Semantic Quality of AAS Submodel Templates: Dataset and LLM-Based Validation
Approach"_.

|                        |                                                                                               |
| ---------------------- | --------------------------------------------------------------------------------------------- |
| Source repository      | https://github.com/mristin/aas-smt-verification-with-llms                                     |
| Copied from commit     | `f0cf891c41e1943f1a47693a7774f4a5011054df`                                                    |
| Archived version       | Zenodo, version 1.0.0, DOI [10.5281/zenodo.19114979](https://doi.org/10.5281/zenodo.19114979) |
| License of the dataset | MIT (see `data/aas-smt-semantic-quality/LICENSE`)                                             |
| Datasheet              | `data/aas-smt-semantic-quality/DATASHEET.md` (copied from the source)                         |

We plan to extend it with own cases for further question sets (see
[questions.md](questions.md#adding-a-question-set)).

## Layout

`experiment_data/` keeps the layout of the source:

```text
experiment_data/{check}/{expected|unexpected}/{case name}/model.json
experiment_data/complex/{mixed|real_elements}/{case name}/model.json
```

Each `model.json` is an AAS environment with one submodel element and its
concept description. **The folder is the ground truth:** `expected` cases are
modelled correctly, `unexpected` cases contain exactly one error of the kind
named by the check. `all_joined_together` merges all cases of one check into a
single environment. The `complex` cases carry several errors in one element
(`mixed`) or are taken verbatim from published IDTA SMTs (`real_elements`).

Most cases contain only the AAS building blocks needed for their check (the
datasheet calls this noise reduction). The submodels have no `idShort`; the
linter addresses them by their `id`, e.g. `urn:submodel_1_0.some_id_short`.

## Checks and error categories

| check | what has to agree | the error to find | example from the dataset | cases used (expected / unexpected) |
| --- | --- | --- | --- | --- |
| `concept_description_to_value_type` | the definition in the concept description and the XSD `valueType` of the Property | the value type does not fit what the concept describes: a date typed as `xs:string` or `xs:long`, a count typed as `xs:string`, a monetary amount typed as `xs:double` where exact decimals are needed | concept description "Component manufacturing date", `valueType` `xs:string` (should be `xs:date`) | 30 / 42 |
| `concept_description_to_unit` | the definition in the concept description and the `unit` in its IEC 61360 data specification | the unit measures a different quantity than the one defined, or the right quantity at the wrong scale | concept description "Energy consumption during operation", unit `m` (should be `Wh` or `J`); "in millijoules" with unit `MJ` | 17 / 14 |
| `concept_description_to_description` | the definition in the concept description and the `description` of the element that references it | the element's description does not match the definition: it contradicts it, negates it, omits a defining part, overlaps only partly, or uses terms that denote a different concept | concept description "Waterproof enclosure length", element description "Non watertight casing length" | 11 / 11 |
| `description_to_id_short` | the `description` of the element and its `idShort` | the identifier does not fit the description | description "Suitable for indoor use", `idShort` `for_outdoor_environments` | 11 / 11 |
| `description_to_display_name` | the `description` of the element and its `displayName` | the name shown to users in AAS tools does not fit the description | description "Suitable for indoor use", display name "For outdoor environments" | 11 / 11 |

The counts are the single cases used by `aaslint bench` (169 in total); they
exclude `all_joined_together` (one per label and check) and the 10 `complex`
cases, which are not labelled per check.

The three text checks share one set of eleven error categories from the source
paper: syntax error, ambiguity, contextual interpretation, omission,
paraphrase, partial overlap, semantic inversion, contradiction, negation
mismatch, terminology mismatch, uncommon phrasing. The value type check
distinguishes domain mismatch (number vs. text vs. date), imprecise string (a
string where a typed value exists) and numeric precision mismatch (`float`,
`double`, `decimal`). The unit check distinguishes semantic mismatch, scale
mismatch and a unit named in the text that differs from the declared one. The
category of a case is the prefix of its folder name.

## Running the benchmark

[`benchmarks/aas-smt-semantic-quality.json`](benchmarks/aas-smt-semantic-quality.json)
maps each check to its question set, excludes `all_joined_together`, fixes the
threshold (0.5) and lists the category prefixes.

```bash
# coverage only, no decider: every case must yield exactly one candidate
aaslint bench benchmarks/aas-smt-semantic-quality.json
#   169 cases, 169 with exactly one candidate

# with a decider; start small with one check
aaslint bench benchmarks/aas-smt-semantic-quality.json \
  --decider-url http://localhost:8000 --check concept_description_to_unit
```

Only the mapped question set is applied to a case. The other question sets may
also find candidates in a case (e.g. the value type set on a unit case), but
the label says nothing about them. Every state, answer and score is written to
`runs/bench-<timestamp>/` (not committed). `report.json` also records the git
commit, whether `questions/`, `views/` or `benchmarks/` had uncommitted changes,
and a sha256 fingerprint of every question set and view used, so each result
can be tied to the exact version that was measured.

## Metrics

Per check:

| metric | meaning |
| --- | --- |
| **ROC-AUC** | probability that an erroneous case scores higher than a correct one (ties count half); independent of any threshold; 0.5 = no better than chance. **Primary metric.** |
| balanced accuracy | mean of recall and specificity at the fixed threshold; robust against unequal class sizes |
| recall | share of erroneous cases with score ≥ threshold |
| false positive rate | share of correct cases with score ≥ threshold |

Per category: how many cases were flagged and their mean score.

## Evaluation rules

The dataset is small (169 cases, 22–72 per check) and is used as a **test set
only**:

1. Questions, views and `Activation` formulas are written from the error
   definitions, not from the cases.
2. The `Activation` formula and the threshold are fixed **before** the first
   run on the dataset and are not tuned afterwards.
3. Improvements (rewording, other formulas, `p(...)` instead of certainties)
   are developed on other data: own cases and real IDTA submodel templates.
   The benchmark file has `"role": "test"`, so `aaslint compare` refuses to
   compare two variants on it (`--allow-test-set` overrides, marked in the
   output).
4. Each new version of a question set is measured once and reported next to
   the earlier results, together with the decider model.
5. A larger or different decider model on unchanged questions is a separate
   experiment axis, not tuning.

## Results

| date | check | questions/views version | decider | AUC | bal. acc. | recall | FPR |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-11-30 | `concept_description_to_unit` | 0.1.0¹ | `strands-decider-2B-qwen3.5-v1-2610`, CPU | 0.71 | 0.50 | 0.00 | 0.00 |

¹ measured before version headers existed; the question set and view were
identical to 0.1.0 apart from the header.

### 2026-11-30 · unit check · strands-decider 2B (baseline)

93 decider calls, no errors. Per category (threshold 0.5):

| category | flagged / cases | mean score |
| --- | --- | --- |
| expected / semantic_match | 0 / 5 | 0.00 |
| expected / semantic_match_scale_invariant | 0 / 7 | 0.00 |
| expected / semantic_match_without_unit_in_description | 0 / 5 | 0.00 |
| unexpected / alternative_instead_unit_in_description | 0 / 5 | 0.03 |
| unexpected / scale_mismatch | 0 / 4 | 0.01 |
| unexpected / semantic_mismatch | 0 / 5 | 0.03 |

Mean probabilities of the subquestions:

| | #1 unit measures the quantity (yes) | #2 right scale (yes) | #3 text names another unit (yes) |
| --- | --- | --- | --- |
| expected | 0.97 | 0.88 | 0.25 |
| unexpected | 0.78 | 0.74 | 0.40 |

Reading: on correct cases the decider is confident and right (no false
positives). On erroneous cases its answers move in the right direction but
rarely cross 50 %, so the error certainties stay near 0 and nothing reaches
the threshold. Semantic mismatches are recognised best (#1 drops to
0.36–0.65), scale mismatches hardly at all. Following the
[evaluation rules](#evaluation-rules) this result stands as the baseline; the
question set is not changed in response to it.

## Notes on the labels

- The label `expected`/`unexpected` fits the content of every case checked
  so far. Paraphrases and synonyms are labelled correct, inversions are
  labelled errors, in all three text checks. This agrees with the question
  sets, which treat paraphrases and synonyms as *not* an error.
- The category name (the folder name below `expected/` or `unexpected/`) does
  not always describe the content. In `description_to_id_short` and
  `description_to_display_name` the names `paraphrase_synonymy` and
  `semantic_inversion` are swapped:

  | folder | idShort / displayName | description | content |
  | --- | --- | --- | --- |
  | `expected/semantic_inversion` | `allowed_voltage` / "Allowed voltage" | "Permitted voltage" | synonym, correct |
  | `unexpected/semantic_inversion` | `maximum_voltage` / "Maximum voltage" | "Permitted voltage" | different concept, error |
  | `unexpected/paraphrase_synonymy` | `end_time` / "End time" | "Start time" | inversion, error |
  | `expected/no_paraphrase_synonymy` | `beginning_time` / "Beginning time" | "Start time" | synonym, correct |

  In `concept_description_to_description` the names fit the content
  (`expected/paraphrase_synonymy`: "beginning time" vs. "start time").
- Consequence: scores and metrics per check are not affected, because they use
  only the label. The per-category tables of the two name checks must be read
  by content: a hit in `unexpected/paraphrase_synonymy` is a detected
  inversion, not a flagged paraphrase.
