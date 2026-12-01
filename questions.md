# Questions

This page gives an overview of the question sets in [`questions/`](questions/):
which modeling error each one is meant to find and which question each
subquestion answers. How to write your own questions and views is explained in
[docs/writing-questions-and-views.md](docs/writing-questions-and-views.md);
how the question sets are evaluated is in [eval_dataset.md](eval_dataset.md).

All question sets and views share one version, currently **0.1.0** (header
`"version"` in every file). Results are always reported together with it.

A question set produces one **score** per candidate element. For every set
below, a **high score means the error is suspected**. All scores are means of
*error certainties* (see [Activation formulas](docs/writing-questions-and-views.md#activation-formulas)):
a subquestion only adds to the score if the decider leans towards the
erroneous answer.

- [Overview](#overview)
- [Semantic checks](#semantic-checks)
  - [Concept description ↔ value type](#concept-description--value-type)
  - [Concept description ↔ unit](#concept-description--unit)
  - [Concept description ↔ element description](#concept-description--element-description)
  - [Description ↔ idShort](#description--idshort)
  - [Description ↔ displayName](#description--displayname)
- [Structural checks](#structural-checks)
  - [Collection of alternatives](#collection-of-alternatives)
- [Adding a question set](#adding-a-question-set)

## Overview

| question set | file | modeling error | candidate | benchmarked |
| --- | --- | --- | --- | --- |
| `semantic.concept-description-to-value-type` | [`cd-value-type.json`](questions/cd-value-type.json) | the `valueType` does not fit the concept | Property | ✅ [dataset](eval_dataset.md) |
| `semantic.concept-description-to-unit` | [`cd-unit.json`](questions/cd-unit.json) | the unit does not fit the defined quantity | Property | ✅ [dataset](eval_dataset.md) |
| `semantic.concept-description-to-description` | [`cd-description.json`](questions/cd-description.json) | the element description does not match its concept | SubmodelElement | ✅ [dataset](eval_dataset.md) |
| `semantic.description-to-id-short` | [`description-id-short.json`](questions/description-id-short.json) | the idShort does not fit the description | SubmodelElement | ✅ [dataset](eval_dataset.md) |
| `semantic.description-to-display-name` | [`description-display-name.json`](questions/description-display-name.json) | the displayName does not fit the description | SubmodelElement | ✅ [dataset](eval_dataset.md) |
| `enum.collection-of-alternatives` | [`enum.json`](questions/enum.json) | a collection of alternatives that should be an enumeration | SubmodelElementCollection | ❌ no labelled data yet |

The five semantic question sets were written from the error definitions of the
dataset (see [eval_dataset.md](eval_dataset.md#checks-and-error-categories)),
without looking at individual cases or decider answers, and their
`Activation` was fixed before the first benchmark run.

## Semantic checks

These checks compare two pieces of an element that have to agree. Each view
shows only those two pieces, so the decider is not distracted by anything
else. Where a concept description is involved, the view shows its
`preferredName`, `definition` (IEC 61360) and `description`; the instructions
say "the concept is given by concept.preferredName and concept.definition (or
concept.description if there is no definition)".

### Concept description ↔ value type

`semantic.concept-description-to-value-type` · [`cd-value-type.json`](questions/cd-value-type.json)

**Error:** the XSD `valueType` of a Property does not fit what its concept
describes: a date stored as `xs:string` or `xs:long`, a count as `xs:string`, a
monetary amount as `xs:double` where exact decimals are needed.

| | |
| --- | --- |
| candidate | `Property` |
| requires | `$.valueType`, `$.conceptDescription` |
| view | [`value-type-and-concept`](views/value-type-and-concept.json): `element.valueType`, `concept.{preferredName, definition, description}` |
| activation | `(#1.false + #2) / 2` |

| # | type | answers the question | error if |
| --- | --- | --- | --- |
| 1 | noul | Is the value type from the right value domain for this concept (text, number, date/time, boolean, binary, URI, duration)? | no |
| 2 | noul | Is there another XSD type that represents the values clearly more precisely (e.g. `xs:date` instead of `xs:string`, `xs:decimal` for money)? | yes |

### Concept description ↔ unit

`semantic.concept-description-to-unit` · [`cd-unit.json`](questions/cd-unit.json)

**Error:** the unit in the IEC 61360 data specification measures a different
quantity than the concept defines, has the wrong scale, or differs from a unit
named in the concept's text.

| | |
| --- | --- |
| candidate | `Property` |
| requires | `$.conceptDescription.unit` |
| view | [`unit-and-concept`](views/unit-and-concept.json): `concept.{preferredName, definition, description, unit}` |
| activation | `(#1.false + #2.false + #3) / 3` |

| # | type | answers the question | error if |
| --- | --- | --- | --- |
| 1 | noul | Does the unit measure the same physical quantity as the concept (energy, force, power, pressure, temperature, …)? | no |
| 2 | noul | If the concept asks for a scale or prefix (milli, kilo, mega), does the unit have it? (yes if no scale is named) | no |
| 3 | noul | Does the concept's text explicitly name a unit that differs from the declared unit? | yes |

### Concept description ↔ element description

`semantic.concept-description-to-description` · [`cd-description.json`](questions/cd-description.json)

**Error:** the element's `description` does not match the definition of its
concept description: it contradicts or negates it, omits a defining part,
overlaps only partly, or uses terms that denote a different concept.
Paraphrases and synonyms are not errors.

| | |
| --- | --- |
| candidate | `SubmodelElement` |
| requires | `$.description`, `$.conceptDescription` |
| view | [`description-and-concept`](views/description-and-concept.json): `element.description`, `concept.{preferredName, definition, description}` |
| activation | `(#1.false + #2 + #3) / 3` |

| # | type | answers the question | error if |
| --- | --- | --- | --- |
| 1 | noul | Do the element description and the concept denote the same concept (paraphrases and synonyms count as the same)? | no |
| 2 | noul | Does the element description contradict the concept, negate it or state its opposite? | yes |
| 3 | noul | Does the element description leave out a defining part of the concept, or cover only part of it? | yes |

### Description ↔ idShort

`semantic.description-to-id-short` · [`description-id-short.json`](questions/description-id-short.json)

**Error:** the `idShort` does not fit the element's `description`, e.g.
description "Suitable for indoor use" with idShort `for_outdoor_environments`.

| | |
| --- | --- |
| candidate | `SubmodelElement` |
| requires | `$.description`, `$.idShort` |
| view | [`description-and-id-short`](views/description-and-id-short.json): `element.{idShort, description}` |
| activation | `(#1.false + #2) / 2` |

| # | type | answers the question | error if |
| --- | --- | --- | --- |
| 1 | noul | Does the idShort name the same thing the description describes (abbreviations, paraphrases and synonyms count as the same)? | no |
| 2 | noul | Does the idShort state the opposite of the description or contradict it? | yes |

### Description ↔ displayName

`semantic.description-to-display-name` · [`description-display-name.json`](questions/description-display-name.json)

**Error:** the `displayName` shown to users in AAS tools does not fit the
element's `description`.

| | |
| --- | --- |
| candidate | `SubmodelElement` |
| requires | `$.description`, `$.displayName` |
| view | [`description-and-display-name`](views/description-and-display-name.json): `element.{displayName, description}` |
| activation | `(#1.false + #2) / 2` |

| # | type | answers the question | error if |
| --- | --- | --- | --- |
| 1 | noul | Does the displayName name the same thing the description describes (abbreviations, paraphrases and synonyms count as the same)? | no |
| 2 | noul | Does the displayName state the opposite of the description or contradict it? | yes |

## Structural checks

### Collection of alternatives

`enum.collection-of-alternatives` · [`enum.json`](questions/enum.json)

**Error:** a `SubmodelElementCollection` whose optional children are mutually
exclusive alternatives (only one of them may be filled in an instance). Per
IDTA guideline such a choice should be modeled as a property with allowed
values (SMT/AllowedValue or an IEC 61360 value list). Known example:
`TransformationMechanism` in *Sizing of Power Drive Trains* (IDTA 02021-1-0):
"only one application mechanism can be selected".

| | |
| --- | --- |
| candidate | `SubmodelElementCollection` |
| requires | – |
| activation | `(#1 + 2 * #2 + #3.singular + 2 * #4.singular + 2 * #5.enum_property) / 8` |

| # | type | view | answers the question |
| --- | --- | --- | --- |
| 1 | noul | [`collection-children-overview`](views/collection-children-overview.json) | Are the children mutually exclusive alternatives? |
| 2 | noul | [`collection-child-concepts`](views/collection-child-concepts.json) | Are all children repeated instances of the same concept (rather a list)? |
| 3 | choice | [`id-description`](views/id-description.json) | Is the idShort singular, plural or uncountable? |
| 4 | choice | [`id-description`](views/id-description.json) | Is the described concept a single thing, several things or uncountable? |
| 5 | choice | [`collection-modeling-decision`](views/collection-modeling-decision.json) | Which modeling is canonical: keep, enum property, list, split? (the view includes the IDTA guideline as text) |

This set is a prototype. Its Activation is still being worked out: `#2`
points towards a *list*, not an enumeration, so its positive weight is under
review. There is no labelled data for it yet.

## Adding a question set

1. Write the view(s) and the question as described in
   [docs/writing-questions-and-views.md](docs/writing-questions-and-views.md);
   `aaslint check` must report no errors.
2. Fix the `Activation` **before** evaluating on labelled data.
3. Add a row to the [overview](#overview) and a section describing the error
   and what each subquestion answers.
4. If there is labelled data, map it in a benchmark file under
   [`benchmarks/`](benchmarks/) and record the result in
   [eval_dataset.md](eval_dataset.md).
