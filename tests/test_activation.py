import json
import re
from pathlib import Path

import pytest

from aaslint.activation import ActivationError, certainty, compile_activation
from aaslint.decider import Answer

SUBQ = {
    "1": {"type": "noul"},
    "3": {"type": "choice", "criteria": {"singular": "", "plural": "", "uncountable": ""}},
    "s": {"type": "score", "criteria": ["low", "mid", "high"]},
}
ANSWERS = {
    "1": Answer("noul", 0.75),
    "3": Answer("choice", "singular", 0.535,
                {"singular": 0.69, "plural": 0.17, "uncountable": 0.14}),
    "s": Answer("score", 1.2, 0.6, {"0": 0.1, "1": 0.6, "2": 0.3}),
}


def _eval(formula):
    return compile_activation(formula, SUBQ).evaluate(ANSWERS)


def test_certainty_formula():
    assert certainty(0.5, 2) == 0.0
    assert certainty(1.0, 2) == 1.0
    assert certainty(0.2, 3) == 0.0          # below uniform
    assert certainty(0.69, 3) == pytest.approx(0.535)  # = decider confidence


def test_references_default_to_certainty():
    r = _eval("#1 + #3.singular + #s")
    assert r["terms"]["#1"] == {"certainty": pytest.approx(0.5), "p": 0.75}
    assert r["terms"]["#3.singular"]["certainty"] == pytest.approx(0.535)
    assert r["terms"]["#s"] == {"value": 1.2}
    assert r["value"] == pytest.approx(0.5 + 0.535 + 1.2)


def test_probability_and_noul_false():
    r = _eval("p(#1) + p(#1.false) + p(#3.plural) + #3.plural + 0 * #s")
    assert r["value"] == pytest.approx(0.75 + 0.25 + 0.17 + 0.0)
    assert _eval("#1.false + 0 * #3.plural + 0 * #s")["value"] == 0.0


def test_score_levels():
    r = _eval("p(#s.1) + #s.1 + 0 * #1 + 0 * #3.plural")
    assert r["value"] == pytest.approx(0.6 + certainty(0.6, 3))


def test_precedence_comparison_and_logic():
    assert _eval("(1 + 2 * 3 - -1) / 8 + 0 * #1 * #3.plural * #s")["value"] == 1.0
    assert _eval("#1 > 0.4 and not #3.plural > 0 or #s < 0")["value"] is True


def test_user_formula_on_enum_question():
    qset = json.loads(Path("questions/enum.json").read_text(encoding="utf-8"))
    subq = {q["id"]: next(iter(q["question"].values())) for q in qset["questions"]}
    act = compile_activation(qset["Activation"], subq)
    assert {r.qid for r in act.refs} == set(subq)


@pytest.mark.parametrize("formula, message", [
    ("#1 + #3.plural", "missing: #s"),
    ("#1 + #3 + #s", "choice needs a label"),
    ("#1 + #3.1 + #s", "unknown label '1'"),
    ("#1.yes + #3.plural + #s", ".true/.false"),
    ("#1 + #3.plural + #s.3", "levels are 0..2"),
    ("#1 + #3.plural + #s + #9", "#9 is not a subquestion"),
    ("#1 + #3.plural + p(#s)", "needs a level"),
    ("#1 + #3.plural + #s +", "formula ends"),
    ("#1 + #3.plural + #s )", "unexpected ')'"),
    ("1 < #1 < 2 + #3.plural + #s", "chained"),
    ("import(#1) + #3.plural + #s", "unexpected 'import'"),
    ("#1 ; #3.plural + #s", "unexpected character"),
    ("  ", "missing"),
])
def test_invalid_formulas(formula, message):
    with pytest.raises(ActivationError, match=re.escape(message)):
        compile_activation(formula, SUBQ)


def test_missing_answer_and_division_by_zero():
    act = compile_activation("#1 + #3.plural + #s", SUBQ)
    with pytest.raises(ActivationError, match="no answer for subquestion #1"):
        act.evaluate({**ANSWERS, "1": None})
    with pytest.raises(ActivationError, match="division by zero"):
        compile_activation("#1 / (#3.plural * 0) + #s", SUBQ).evaluate(ANSWERS)
