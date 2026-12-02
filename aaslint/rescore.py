"""``aaslint rescore``: re-evaluate Activation formulas on a stored run.

No decider is called. The stored answers are combined with the *current*
``Activation`` of each question set (or a formula given on the command line),
so formulas can be prototyped quickly. Rescoring is only valid while the
subquestions themselves are unchanged: if a subquestion of the current
question set differs from what was asked in the run, that set is skipped.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .activation import ActivationError, compile_activation
from .decider import Answer


def _load_run(run_dir: Path) -> dict[str, list[dict[str, Any]]]:
    """``{question_set_id: [question run payload, ...]}`` from a run folder."""
    by_set: dict[str, list[dict[str, Any]]] = {}
    for path in sorted((run_dir / "questions").glob("*/*.json")):
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        by_set.setdefault(doc["question_set_id"], []).append(doc)
    return by_set


def _load_question_sets(questions_dir: Path, tag: str | None = None) -> dict[str, dict[str, Any]]:
    from .corpus import corpus_files

    out: dict[str, dict[str, Any]] = {}
    for path in (cf.path for cf in corpus_files(questions_dir, tag)):
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except json.JSONDecodeError:
            continue
        out[str(doc.get("id", ""))] = doc
    return out


def _asked_subquestions(qruns: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    asked: dict[str, dict[str, Any]] = {}
    for qrun in qruns:
        for sq in qrun["subquestions"]:
            asked.setdefault(sq["subquestion_id"], sq["question"])
    return asked


def _current_subquestions(qset: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for subq in qset.get("questions", []):
        qdef = subq.get("question")
        if isinstance(qdef, dict) and len(qdef) == 1:
            out[str(subq.get("id", "?"))] = next(iter(qdef.values()))
    return out


def _answer(payload: dict[str, Any] | None) -> Answer | None:
    if payload is None:
        return None
    return Answer(
        type=payload["type"],
        value=payload["value"],
        confidence=payload.get("confidence"),
        probabilities=payload.get("probabilities") or {},
        model=payload.get("model", ""),
    )


def rescore(
    run_dir: Path,
    questions_dir: Path,
    activation: str | None = None,
    question_set: str | None = None,
    tag: str | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    warnings: list[str] = []
    run = _load_run(run_dir)
    if not run:
        raise SystemExit(f"aaslint rescore: no question runs found in {run_dir}/questions")
    if question_set is not None:
        if question_set not in run:
            raise SystemExit(
                f"aaslint rescore: question set {question_set!r} is not in this run "
                f"(found: {', '.join(run)})"
            )
        run = {question_set: run[question_set]}
    if activation is not None and len(run) > 1:
        raise SystemExit(
            "aaslint rescore: --activation needs --question-set when the run "
            f"contains several question sets ({', '.join(run)})"
        )

    current = _load_question_sets(questions_dir, tag)
    results: list[dict[str, Any]] = []
    for qset_id, qruns in run.items():
        asked = _asked_subquestions(qruns)
        if activation is None:
            qset = current.get(qset_id)
            if qset is None:
                warnings.append(f"question set '{qset_id}' not found in {questions_dir}")
                continue
            if _current_subquestions(qset) != asked:
                warnings.append(
                    f"question set '{qset_id}': subquestions changed since the run; "
                    "rescoring needs a new decider run"
                )
                continue
            formula = qset.get("Activation", "")
        else:
            formula = activation
        try:
            compiled = compile_activation(formula, asked)
        except ActivationError as ex:
            warnings.append(f"question set '{qset_id}' has an invalid Activation: {ex}")
            continue

        for qrun in qruns:
            answers = {sq["subquestion_id"]: _answer(sq["answer"]) for sq in qrun["subquestions"]}
            try:
                result = {**compiled.evaluate(answers), "error": None}
            except ActivationError as ex:
                result = {"formula": compiled.formula, "terms": {}, "value": None,
                          "error": str(ex)}
            results.append({
                "question_set_id": qset_id,
                "question_set_version": qrun.get("question_set_version"),
                "candidate_id": qrun["candidate_id"],
                "activation": result,
            })

    results.sort(key=lambda r: (r["question_set_id"], _sort_key(r["activation"]["value"])))
    return results, warnings


def _sort_key(value: Any) -> float:
    if value is None:
        return float("inf")
    return -float(value)


def _print_table(results: list[dict[str, Any]]) -> None:
    current = None
    for r in results:
        act = r["activation"]
        if r["question_set_id"] != current:
            current = r["question_set_id"]
            print(f"\n{current}\n  {act['formula']}\n  (terms: certainty/probability)")
        value = act["value"]
        shown = "  error" if value is None else (
            f"{str(value):>7}" if isinstance(value, bool) else f"{value:7.3f}")
        terms = " ".join(
            f"{k}={t['value']:.2f}" if "value" in t
            else f"{k}={t['certainty']:.2f}/{t['p']:.2f}"
            for k, t in act["terms"].items()
        )
        print(f"  {shown}  {r['candidate_id']}  {terms or act['error']}")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="aaslint rescore",
        description="Re-evaluate Activation formulas on a stored run (no decider calls)",
    )
    parser.add_argument("run_dir", help="Run folder, e.g. runs/20261127-175341")
    parser.add_argument("--questions-dir", default="questions",
                        help="Directory with the current question JSON files")
    parser.add_argument("--activation", default=None,
                        help="Try this formula instead of the one in the question file")
    parser.add_argument("--question-set", default=None,
                        help="Only rescore this question set id")
    parser.add_argument("--tag", default=None,
                        help="Use the test variant questions test-<tag>-*.json")
    parser.add_argument("--table", action="store_true",
                        help="Print a ranked table instead of JSON")
    args = parser.parse_args(argv)

    from .corpus import TagError, validate_tag

    try:
        validate_tag(args.tag, Path(args.questions_dir))
    except TagError as ex:
        print(f"aaslint rescore: {ex}", file=sys.stderr)
        return 2
    results, warnings = rescore(Path(args.run_dir), Path(args.questions_dir),
                                args.activation, args.question_set, args.tag)
    if args.table:
        _print_table(results)
        for w in warnings:
            print(f"warning: {w}", file=sys.stderr)
    else:
        print(json.dumps({"run": args.run_dir, "warnings": warnings,
                          "results": results}, indent=2, ensure_ascii=False))
    return 0
