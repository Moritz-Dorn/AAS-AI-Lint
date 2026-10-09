# AAS-AI-Lint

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

## License

Licensed under the EUPL-1.2. See `LICENSE` for the full license text. The dataset in `data/aas-smt-semantic-quality/` keeps its own MIT license.
