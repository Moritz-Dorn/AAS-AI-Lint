"""Activation formulas: combine the subquestion answers of one question set.

Grammar (no ``eval``)::

    expr    := or
    or      := and ("or" and)*
    and     := not ("and" not)*
    not     := "not" not | cmp
    cmp     := sum (("<" | "<=" | ">" | ">=" | "==" | "!=") sum)?
    sum     := product (("+" | "-") product)*
    product := unary (("*" | "/") unary)*
    unary   := "-" unary | atom
    atom    := NUMBER | ref | "p(" ref ")" | "(" expr ")"
    ref     := "#" ID ("." LABEL)?

What a reference means, by subquestion type:

==========  ====================  ========================================
type        ``#id[.label]``        ``p(#id[.label])``
==========  ====================  ========================================
noul        ``#1`` / ``#1.true``:  probability of yes; ``#1.false``:
            certainty of yes;      probability of no
            ``#1.false``: of no
choice      ``#3.plural`` (label   probability of the label
            required, by name)
score       ``#s``: expected       ``p(#s.2)``: probability of level 2
            score; ``#s.2``:
            certainty of level 2
==========  ====================  ========================================

Certainty of a label with probability ``p`` among ``N`` options is
``max(0, (N*p - 1) / (N - 1))`` -- 0 at or below uniform, 1 if certain. For
the chosen label this equals the decider's own ``confidence``. A noul is a
choice with N = 2, so the certainty of yes is ``max(0, 2p - 1)``.

Every subquestion of the set must be referenced in the formula.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

from .decider import Answer


class ActivationError(ValueError):
    pass


_TOKEN = re.compile(
    r"\s*(?:"
    r"(?P<num>\d+(?:\.\d*)?|\.\d+)"
    r"|(?P<ref>#[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)?)"
    r"|(?P<op><=|>=|==|!=|[-+*/()<>])"
    r"|(?P<word>[A-Za-z_]\w*)"
    r")"
)
_CMP = {"<", "<=", ">", ">=", "==", "!="}


@dataclass(frozen=True)
class Ref:
    qid: str
    label: str | None
    prob: bool  # True inside p(...)

    def __str__(self) -> str:
        ref = f"#{self.qid}" + (f".{self.label}" if self.label else "")
        return f"p({ref})" if self.prob else ref


def _tokenize(text: str) -> list[tuple[str, str]]:
    tokens, pos = [], 0
    text = text.rstrip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise ActivationError(f"unexpected character at {pos}: {text[pos:]!r}")
        pos = m.end()
        kind = m.lastgroup
        tokens.append((kind, m.group(kind)))
    return tokens


class _Parser:
    def __init__(self, text: str):
        self.tokens = _tokenize(text)
        self.i = 0

    def peek(self) -> tuple[str, str] | None:
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def take(self, value: str | None = None) -> tuple[str, str]:
        tok = self.peek()
        if tok is None or (value is not None and tok[1] != value):
            raise ActivationError(
                f"expected {value or 'a term'}, got {tok[1] if tok else 'end of formula'!r}"
            )
        self.i += 1
        return tok

    def at(self, *values: str) -> bool:
        tok = self.peek()
        return tok is not None and tok[0] in ("op", "word") and tok[1] in values

    def parse(self):
        node = self.or_()
        if self.peek() is not None:
            raise ActivationError(f"unexpected {self.peek()[1]!r}")
        return node

    def or_(self):
        node = self.and_()
        while self.at("or"):
            self.take()
            node = ("or", node, self.and_())
        return node

    def and_(self):
        node = self.not_()
        while self.at("and"):
            self.take()
            node = ("and", node, self.not_())
        return node

    def not_(self):
        if self.at("not"):
            self.take()
            return ("not", self.not_())
        return self.cmp()

    def cmp(self):
        node = self.sum()
        if self.at(*_CMP):
            op = self.take()[1]
            node = (op, node, self.sum())
            if self.at(*_CMP):
                raise ActivationError("chained comparisons are not allowed")
        return node

    def sum(self):
        node = self.product()
        while self.at("+", "-"):
            op = self.take()[1]
            node = (op, node, self.product())
        return node

    def product(self):
        node = self.unary()
        while self.at("*", "/"):
            op = self.take()[1]
            node = (op, node, self.unary())
        return node

    def unary(self):
        if self.at("-"):
            self.take()
            return ("neg", self.unary())
        return self.atom()

    def atom(self):
        tok = self.peek()
        if tok is None:
            raise ActivationError("formula ends unexpectedly")
        kind, value = tok
        if kind == "num":
            self.take()
            return ("num", float(value))
        if kind == "ref":
            self.take()
            return ("ref", _ref(value, prob=False))
        if kind == "word" and value == "p":
            self.take()
            self.take("(")
            kind, value = self.take()
            if kind != "ref":
                raise ActivationError("p(...) takes exactly one #reference")
            self.take(")")
            return ("ref", _ref(value, prob=True))
        if value == "(":
            self.take()
            node = self.or_()
            self.take(")")
            return node
        raise ActivationError(f"unexpected {value!r}")


def _ref(text: str, prob: bool) -> Ref:
    qid, _, label = text[1:].partition(".")
    return Ref(qid, label or None, prob)


def _refs(node) -> list[Ref]:
    if node[0] == "ref":
        return [node[1]]
    if node[0] == "num":
        return []
    return [r for child in node[1:] for r in _refs(child)]


@dataclass(frozen=True)
class Activation:
    formula: str
    tree: Any
    refs: tuple[Ref, ...]

    def evaluate(self, answers: Mapping[str, Answer]) -> dict[str, Any]:
        """Return ``{"formula", "terms", "value"}``; ``terms`` holds every
        referenced value (and its probability) for traceability."""
        terms: dict[str, dict[str, float]] = {}
        for ref in self.refs:
            if ref.qid not in answers or answers[ref.qid] is None:
                raise ActivationError(f"no answer for subquestion #{ref.qid}")
            plain = Ref(ref.qid, ref.label, False)
            terms[str(plain)] = _term(plain, answers[ref.qid])
        value = _eval(self.tree, terms)
        return {"formula": self.formula, "terms": terms, "value": value}


def compile_activation(formula: str, subquestions: Mapping[str, Mapping[str, Any]]) -> Activation:
    """Parse ``formula`` and check it against ``{subquestion_id: question_def}``.

    ``question_def`` is the inner definition with ``type`` and ``criteria``.
    """
    if not isinstance(formula, str) or not formula.strip():
        raise ActivationError("Activation formula is missing")
    tree = _Parser(formula).parse()
    refs = tuple(_refs(tree))
    for ref in refs:
        if ref.qid not in subquestions:
            raise ActivationError(f"#{ref.qid} is not a subquestion of this question")
        _check_ref(ref, subquestions[ref.qid])
    missing = [q for q in subquestions if q not in {r.qid for r in refs}]
    if missing:
        raise ActivationError(
            "every subquestion must appear in the formula; missing: "
            + ", ".join(f"#{q}" for q in missing)
        )
    return Activation(formula.strip(), tree, refs)


def _check_ref(ref: Ref, qdef: Mapping[str, Any]) -> None:
    qtype = qdef.get("type")
    if qtype == "noul":
        if ref.label not in (None, "true", "false"):
            raise ActivationError(f"{ref}: noul answers only have .true/.false")
    elif qtype == "choice":
        labels = list((qdef.get("criteria") or {}).keys())
        if ref.label is None:
            raise ActivationError(
                f"{ref}: choice needs a label, one of {', '.join(labels)}")
        if ref.label not in labels:
            raise ActivationError(
                f"{ref}: unknown label {ref.label!r} (known: {', '.join(labels)})")
    elif qtype == "score":
        levels = len(qdef.get("criteria") or [])
        if ref.label is None:
            if ref.prob:
                raise ActivationError(f"{ref}: p(...) of a score needs a level")
        elif not ref.label.isdigit() or int(ref.label) >= levels:
            raise ActivationError(f"{ref}: score levels are 0..{levels - 1}")
    else:
        raise ActivationError(f"#{ref.qid}: unknown question type {qtype!r}")


def certainty(p: float, n: int) -> float:
    if n <= 1:
        return 1.0
    return max(0.0, min(1.0, (n * p - 1.0) / (n - 1.0)))


def _term(ref: Ref, answer: Answer) -> dict[str, float]:
    if answer.type == "noul":
        p_yes = float(answer.value)
        p = 1.0 - p_yes if ref.label == "false" else p_yes
        return {"certainty": certainty(p, 2), "p": p}
    if answer.type == "choice":
        p = answer.probabilities.get(ref.label, 0.0)
        return {"certainty": certainty(p, len(answer.probabilities)), "p": p}
    if ref.label is None:  # score without level: expected score
        return {"value": float(answer.value)}
    p = answer.probabilities.get(ref.label, 0.0)
    return {"certainty": certainty(p, len(answer.probabilities)), "p": p}


def _eval(node, terms: dict[str, dict[str, float]]):
    op = node[0]
    if op == "num":
        return node[1]
    if op == "ref":
        ref: Ref = node[1]
        term = terms[str(Ref(ref.qid, ref.label, False))]
        if "value" in term:
            return term["value"]
        return term["p"] if ref.prob else term["certainty"]
    if op == "neg":
        return -_eval(node[1], terms)
    if op == "not":
        return not _eval(node[1], terms)
    a = _eval(node[1], terms)
    if op == "and":
        return bool(a) and bool(_eval(node[2], terms))
    if op == "or":
        return bool(a) or bool(_eval(node[2], terms))
    b = _eval(node[2], terms)
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if op == "/":
        if b == 0:
            raise ActivationError("division by zero")
        return a / b
    return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b,
            "==": a == b, "!=": a != b}[op]
