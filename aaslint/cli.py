"""CLI: generate candidate views and (optionally) ask the decider."""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .activation import Activation, ActivationError, compile_activation
from .decider import Answer, Decider, DeciderUnavailable, create_decider
from .corpus import TagError, corpus_files, validate_tag
from .model import AasModel, ElementNode
from .versioning import corpus_version, run_identity
from .views import View, ViewError, build_view, has_value, load_view, type_matches


@dataclass(frozen=True)
class ViewUsage:
    question_set_id: str
    subquestion_id: str
    subquestion_name: str


@dataclass
class GeneratedView:
    view_id: str
    state: dict[str, Any]
    used_by: list[ViewUsage]


@dataclass
class SubquestionRun:
    subquestion_id: str
    subquestion_name: str
    view_id: str
    view_version: str | None
    question_name: str
    question: dict[str, Any]
    state: Any
    answer: Answer | None = None
    error: str | None = None


@dataclass
class QuestionRun:
    """All subquestions of one question set applied to one candidate."""

    question_set_id: str
    question_set_version: str | None
    candidate_id: str
    candidate_type: str
    subquestions: list[SubquestionRun]
    activation: Activation | None = None
    activation_result: dict[str, Any] | None = None
    activation_error: str | None = None


@dataclass
class ElementRun:
    element_id: str
    element_type: str
    generated_views: list[GeneratedView]


def _safe_segment(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._-")
    return safe or "element"


def _iter_nodes(node: ElementNode):
    yield node
    for child in node.children:
        yield from _iter_nodes(child)


def _all_nodes(model: AasModel) -> list[ElementNode]:
    out: list[ElementNode] = []
    for sm in model.submodels:
        out.extend(_iter_nodes(sm))
    return out


def _load_views(
    views_dir: Path, tag: str | None = None
) -> tuple[dict[str, View], list[str]]:
    """Released views, or with ``tag`` the views of that test variant."""
    index: dict[str, View] = {}
    warnings: list[str] = []
    for cf in corpus_files(views_dir, tag):
        path = cf.path
        try:
            view = load_view(path)
        except ViewError as ex:
            warnings.append(f"invalid view '{path.name}': {ex}")
            continue

        if view.id in index:
            warnings.append(
                f"duplicate view id '{view.id}' in '{path.name}' (already loaded)"
            )
            continue
        index[view.id] = view
    return index, warnings


def _load_questions(
    questions_dir: Path, tag: str | None = None
) -> tuple[list[dict[str, Any]], list[str]]:
    """Released question sets, or with ``tag`` those of that test variant.

    Each dict gets ``__file__`` (the file actually loaded) and
    ``__replaces__`` (the released file a variant replaces, else None).
    """
    docs: list[dict[str, Any]] = []
    warnings: list[str] = []
    for cf in corpus_files(questions_dir, tag):
        path = cf.path
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except json.JSONDecodeError as ex:
            warnings.append(f"invalid question '{path.name}': {ex}")
            continue
        doc["__file__"] = path.name
        doc["__replaces__"] = cf.replaces.name if cf.replaces else None
        docs.append(doc)
    return docs, warnings


def _select_candidates(
    model: AasModel, candidate_type: str, requires: list[str] | None = None
) -> list[ElementNode]:
    nodes = _all_nodes(model)
    return [
        n for n in nodes
        if type_matches(n.model_type, (candidate_type,))
        and all(has_value(n, sel) for sel in requires or [])
    ]


def _generate(
    model: AasModel,
    questions: list[dict[str, Any]],
    views: dict[str, View],
    candidate_patterns: list[str] | None = None,
) -> tuple[list[ElementRun], list[QuestionRun], list[str]]:
    warnings: list[str] = []
    question_runs: list[QuestionRun] = []
    warned_missing_view: set[tuple[str, str]] = set()
    warned_unknown_view: set[tuple[str, str, str]] = set()
    by_element: dict[str, ElementRun] = {}
    by_element_view_key: dict[str, dict[str, GeneratedView]] = {}

    for question_set in questions:
        qset_id = question_set.get("id", "unknown")
        candidate_type = question_set.get("Candidate")
        if not candidate_type:
            warnings.append(f"question set '{qset_id}' has no Candidate")
            continue

        activation = _compile_activation(question_set, warnings)
        try:
            candidates = _select_candidates(
                model, candidate_type, question_set.get("Requires")
            )
        except ViewError as ex:
            warnings.append(f"question set '{qset_id}' has an invalid Requires: {ex}")
            continue
        if candidate_patterns:
            candidates = [
                c for c in candidates
                if any(fnmatch.fnmatchcase(c.path, p) for p in candidate_patterns)
            ]
        for candidate in candidates:
            entry = by_element.setdefault(
                candidate.path,
                ElementRun(
                    element_id=candidate.path,
                    element_type=candidate.model_type,
                    generated_views=[],
                ),
            )
            view_key_map = by_element_view_key.setdefault(candidate.path, {})
            qrun = QuestionRun(
                question_set_id=str(qset_id),
                question_set_version=question_set.get("version"),
                candidate_id=candidate.path,
                candidate_type=candidate.model_type,
                subquestions=[],
                activation=activation,
            )
            question_runs.append(qrun)

            for subq in question_set.get("questions", []):
                view_ref = (subq.get("view") or "").strip()
                if not view_ref:
                    key = (str(qset_id), str(subq.get("id", "?")))
                    if key not in warned_missing_view:
                        warnings.append(
                            f"question set '{qset_id}' subquestion '{subq.get('id', '?')}' has no view"
                        )
                        warned_missing_view.add(key)
                    continue

                view = views.get(view_ref)
                if view is None:
                    warn_key = (
                        str(qset_id),
                        str(subq.get("id", "?")),
                        str(view_ref),
                    )
                    if warn_key not in warned_unknown_view:
                        warnings.append(
                            f"question set '{qset_id}' subquestion '{subq.get('id', '?')}' references unknown view id '{view_ref}'"
                        )
                        warned_unknown_view.add(warn_key)
                    continue

                try:
                    state = build_view(model, candidate.path, view)
                except Exception as ex:  # pragma: no cover - defensive
                    warnings.append(
                        f"view build failed for element '{candidate.path}' and view '{view.id}': {ex}"
                    )
                    continue

                usage = ViewUsage(
                    question_set_id=str(qset_id),
                    subquestion_id=str(subq.get("id", "?")),
                    subquestion_name=str(subq.get("name", "")),
                )
                dedupe_key = (
                    f"{view.id}\0"
                    f"{json.dumps(state, sort_keys=True, ensure_ascii=False)}"
                )
                generated = view_key_map.get(dedupe_key)
                if generated is None:
                    generated = GeneratedView(
                        view_id=view.id,
                        state=state,
                        used_by=[],
                    )
                    view_key_map[dedupe_key] = generated
                    entry.generated_views.append(generated)
                generated.used_by.append(usage)

                qdef = subq.get("question")
                if not (isinstance(qdef, dict) and len(qdef) == 1):
                    warnings.append(
                        f"question set '{qset_id}' subquestion '{subq.get('id', '?')}' "
                        "must define exactly one named question"
                    )
                    continue
                ((qname, qbody),) = qdef.items()
                qrun.subquestions.append(
                    SubquestionRun(
                        subquestion_id=usage.subquestion_id,
                        subquestion_name=usage.subquestion_name,
                        view_id=view.id,
                        view_version=view.version,
                        question_name=str(qname),
                        question=qbody,
                        state=state,
                    )
                )

    return list(by_element.values()), question_runs, warnings


def _compile_activation(
    question_set: dict[str, Any], warnings: list[str]
) -> Activation | None:
    qset_id = question_set.get("id", "unknown")
    subquestions: dict[str, dict[str, Any]] = {}
    for subq in question_set.get("questions", []):
        qdef = subq.get("question")
        if isinstance(qdef, dict) and len(qdef) == 1:
            (body,) = qdef.values()
            subquestions[str(subq.get("id", "?"))] = body
    try:
        return compile_activation(question_set.get("Activation", ""), subquestions)
    except ActivationError as ex:
        warnings.append(f"question set '{qset_id}' has an invalid Activation: {ex}")
        return None


def _evaluate_activations(question_runs: list[QuestionRun]) -> None:
    for qrun in question_runs:
        if qrun.activation is None:
            continue
        answers = {sq.subquestion_id: sq.answer for sq in qrun.subquestions}
        try:
            qrun.activation_result = qrun.activation.evaluate(answers)
        except ActivationError as ex:
            qrun.activation_error = str(ex)


def _ask_decider(decider: Decider, question_runs: list[QuestionRun],
                 progress: bool = False) -> list[str]:
    """One isolated decider call per subquestion; failures are recorded, not raised.

    With ``progress`` one line ``[i/n] <question set> <candidate> #<id>`` per
    call goes to stderr before the call.
    """
    warnings: list[str] = []
    total = sum(len(q.subquestions) for q in question_runs)
    done = 0
    for qrun in question_runs:
        for sq in qrun.subquestions:
            done += 1
            if progress:
                print(f"[{done}/{total}] {qrun.question_set_id} {qrun.candidate_id} "
                      f"#{sq.subquestion_id}", file=sys.stderr, flush=True)
            try:
                sq.answer = decider.ask(sq.state, sq.question_name, sq.question)
            except DeciderUnavailable:
                raise
            except Exception as ex:
                sq.error = f"{type(ex).__name__}: {ex}"
                warnings.append(
                    f"decider failed for question set '{qrun.question_set_id}', "
                    f"candidate '{qrun.candidate_id}', subquestion "
                    f"'{sq.subquestion_id}': {sq.error}"
                )
    return warnings


def _answer_payload(answer: Answer | None) -> dict[str, Any] | None:
    if answer is None:
        return None
    return {
        "type": answer.type,
        "value": answer.value,
        "confidence": answer.confidence,
        "probabilities": answer.probabilities,
        "model": answer.model,
    }


def _question_run_payload(qrun: QuestionRun, with_state: bool) -> dict[str, Any]:
    subs = []
    for sq in qrun.subquestions:
        item: dict[str, Any] = {
            "subquestion_id": sq.subquestion_id,
            "subquestion_name": sq.subquestion_name,
            "view_id": sq.view_id,
            "view_version": sq.view_version,
            "question_name": sq.question_name,
            "answer": _answer_payload(sq.answer),
            "error": sq.error,
        }
        if with_state:
            item["question"] = sq.question
            item["state"] = sq.state
        subs.append(item)
    return {
        "question_set_id": qrun.question_set_id,
        "question_set_version": qrun.question_set_version,
        "candidate_id": qrun.candidate_id,
        "candidate_type": qrun.candidate_type,
        "activation": _activation_payload(qrun),
        "subquestions": subs,
    }


def _activation_payload(qrun: QuestionRun) -> dict[str, Any] | None:
    if qrun.activation is None:
        return None
    if qrun.activation_result is not None:
        return {**qrun.activation_result, "error": None}
    return {
        "formula": qrun.activation.formula,
        "terms": {},
        "value": None,
        "error": qrun.activation_error,
    }


def _write_run_artifacts(
    runs_dir: Path,
    aas_file: Path,
    model: AasModel,
    element_runs: list[ElementRun],
    question_runs: list[QuestionRun],
    warnings: list[str],
    decider_info: dict[str, Any] | None,
    corpus: dict[str, Any],
    identity: dict[str, Any],
) -> Path:
    now = datetime.now()
    run_id = now.strftime("%Y%m%d-%H%M%S") + (f"-{identity['tag']}" if identity["tag"] else "")
    run_dir = runs_dir / run_id
    candidates_dir = run_dir / "candidates"
    candidates_dir.mkdir(parents=True, exist_ok=False)

    for element_run in element_runs:
        element_dir = candidates_dir / _safe_segment(element_run.element_id)
        views_dir = element_dir / "views"
        views_dir.mkdir(parents=True, exist_ok=True)

        with open(element_dir / "metadata.json", "w", encoding="utf-8") as fh:
            json.dump(
                {
                    "candidate_id": element_run.element_id,
                    "candidate_type": element_run.element_type,
                },
                fh,
                indent=2,
            )

        for i, generated in enumerate(element_run.generated_views, start=1):
            filename = f"{i:03d}__{_safe_segment(generated.view_id)}.json"
            payload = {
                "view_id": generated.view_id,
                "question_set_ids": sorted({u.question_set_id for u in generated.used_by}),
                "subquestion_ids": sorted({u.subquestion_id for u in generated.used_by}),
                "used_by": [
                    {
                        "question_set_id": u.question_set_id,
                        "subquestion_id": u.subquestion_id,
                        "subquestion_name": u.subquestion_name,
                    }
                    for u in generated.used_by
                ],
                "state": generated.state,
            }
            with open(views_dir / filename, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)

    for qrun in question_runs:
        qdir = run_dir / "questions" / _safe_segment(qrun.question_set_id)
        qdir.mkdir(parents=True, exist_ok=True)
        with open(qdir / f"{_safe_segment(qrun.candidate_id)}.json", "w",
                  encoding="utf-8") as fh:
            json.dump({"corpus_id": identity["corpus_id"], "tag": identity["tag"],
                       **_question_run_payload(qrun, with_state=True)}, fh,
                      indent=2, ensure_ascii=False)

    summary = {
        "run": {
            "id": run_id,
            "kind": "lint",
            "created": now.isoformat(timespec="seconds"),
            **identity,
            "decider": decider_info,
            "input": str(aas_file),
        },
        "aas_file": str(aas_file),
        "corpus_version": corpus["version"],
        "corpus": corpus,
        "decider": decider_info,
        "validation_messages": [m.__dict__ for m in model.validation_messages],
        "warnings": warnings,
        "candidates": [
            {
                "candidate_id": e.element_id,
                "candidate_type": e.element_type,
                "generated_views": len(e.generated_views),
                "view_usages": sum(len(g.used_by) for g in e.generated_views),
            }
            for e in element_runs
        ],
        "generated_views": sum(len(e.generated_views) for e in element_runs),
        "view_usages": sum(
            sum(len(g.used_by) for g in e.generated_views) for e in element_runs
        ),
        "question_runs": len(question_runs),
        "decider_calls": _count_calls(question_runs),
    }
    with open(run_dir / "summary.json", "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)

    return run_dir


def _count_calls(question_runs: list[QuestionRun]) -> int:
    return sum(
        1 for q in question_runs for sq in q.subquestions
        if sq.answer is not None or sq.error is not None
    )


def _print_default_report(
    aas_file: Path,
    model: AasModel,
    element_runs: list[ElementRun],
    question_runs: list[QuestionRun],
    warnings: list[str],
    decider_info: dict[str, Any] | None,
    corpus: dict[str, Any],
    identity: dict[str, Any],
):
    generated_views = sum(len(e.generated_views) for e in element_runs)
    view_usages = sum(
        sum(len(g.used_by) for g in e.generated_views) for e in element_runs
    )
    recommendations = [
        {
            "element_id": e.element_id,
            "recommendation": (
                "Review the activation scores in question_runs for this element."
            ),
            "generated_views": len(e.generated_views),
            "view_usages": sum(len(g.used_by) for g in e.generated_views),
        }
        for e in element_runs
    ]

    report = {
        "file": str(aas_file),
        "corpus_version": corpus["version"],
        "corpus_id": identity["corpus_id"],
        "tag": identity["tag"],
        "variants": identity["variants"],
        "elements_with_views": len(element_runs),
        "generated_views": generated_views,
        "view_usages": view_usages,
        "validation_messages": [m.__dict__ for m in model.validation_messages],
        "warnings": warnings,
        "recommendations": recommendations,
        "decider": decider_info,
        "decider_calls": _count_calls(question_runs),
        "question_runs": [
            _question_run_payload(q, with_state=False) for q in question_runs
        ],
    }
    print(json.dumps(report, indent=2))


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["decider-check"]:
        from .decidercheck import main as decider_check_main

        return decider_check_main(argv[1:])
    if argv[:1] == ["gui"]:
        from .gui.server import main as gui_main

        return gui_main(argv[1:])
    if argv[:1] == ["rescore"]:
        from .rescore import main as rescore_main

        return rescore_main(argv[1:])
    if argv[:1] == ["runs"]:
        from .runs import main as runs_main

        return runs_main(argv[1:])
    if argv[:1] == ["compare"]:
        from .compare import main as compare_main

        return compare_main(argv[1:])
    if argv[:1] == ["set-version"]:
        from .versioning import main as set_version_main

        return set_version_main(argv[1:])
    if argv[:1] == ["bench"]:
        from .bench import main as bench_main

        return bench_main(argv[1:])
    if argv[:1] == ["view"]:
        from .preview import main as view_main

        return view_main(argv[1:])
    if argv[:1] == ["check"]:
        from .check import main as check_main

        return check_main(argv[1:])

    parser = argparse.ArgumentParser(
        prog="aaslint",
        description=(
            "Lint an AAS file. Use 'aaslint rescore <run_dir>' to re-evaluate "
            "Activation formulas on a stored run."
        ),
    )
    parser.add_argument("aas_file", help="Path to an AAS JSON file")
    parser.add_argument(
        "--questions-dir",
        default="questions",
        help="Directory with question JSON files",
    )
    parser.add_argument(
        "--views-dir",
        default="views",
        help="Directory with view JSON files",
    )
    parser.add_argument(
        "--runs-dir",
        default="runs",
        help="Base directory for verbose run artifacts",
    )
    parser.add_argument(
        "--lang",
        default="en",
        help="Preferred language for language string fields",
    )
    parser.add_argument(
        "--run",
        action="store_true",
        help="Verbose mode: write run artifacts under runs/<run_id>/...",
    )
    parser.add_argument(
        "--progress",
        action="store_true",
        help="Print one line [i/n] per decider call to stderr",
    )

    parser.add_argument(
        "--tag",
        default=None,
        help="Use the test variants test-<tag>-*.json instead of the released files",
    )
    parser.add_argument(
        "--question-set",
        action="append",
        metavar="ID",
        help="Only run this question set (repeatable)",
    )
    parser.add_argument(
        "--candidate",
        action="append",
        metavar="PATH",
        help=(
            "Only examine candidates whose path matches (repeatable, "
            "wildcards allowed, e.g. '*.TransformationMechanism')"
        ),
    )
    parser.add_argument(
        "--decider-url",
        default=None,
        help=(
            "Base URL of the decider server, e.g. http://localhost:8000 for a "
            "local strands-decider. Without it no decider is called."
        ),
    )
    parser.add_argument(
        "--decider-model",
        default="strands-decider-2B-qwen3.5-v1-2610",
        help="Model name sent to the decider server",
    )
    parser.add_argument(
        "--decider-backend",
        default="systemone",
        help="Decider backend (see aaslint.decider.register_backend)",
    )
    parser.add_argument(
        "--decider-timeout",
        type=float,
        default=120.0,
        help="Timeout per decider call in seconds",
    )

    args = parser.parse_args(argv)

    aas_file = Path(args.aas_file)
    questions_dir = Path(args.questions_dir)
    views_dir = Path(args.views_dir)
    runs_dir = Path(args.runs_dir)

    try:
        validate_tag(args.tag, questions_dir, views_dir)
    except TagError as ex:
        print(f"aaslint: {ex}", file=sys.stderr)
        return 2

    model = AasModel.load(aas_file, lang=args.lang)
    views, view_warnings = _load_views(views_dir, args.tag)
    questions, question_warnings = _load_questions(questions_dir, args.tag)
    if args.question_set:
        known = {str(q.get("id")) for q in questions}
        unknown = [q for q in args.question_set if q not in known]
        if unknown:
            print(
                f"aaslint: unknown question set(s) {', '.join(unknown)} "
                f"(known: {', '.join(sorted(known))})",
                file=sys.stderr,
            )
            return 2
        questions = [q for q in questions if str(q.get("id")) in args.question_set]
    element_runs, question_runs, gen_warnings = _generate(
        model, questions, views, args.candidate
    )
    warnings = view_warnings + question_warnings + gen_warnings
    corpus = corpus_version(questions, views.values())
    if corpus["problem"]:
        warnings.append(f"questions/views version: {corpus['problem']}")
    identity = run_identity(questions, views, args.tag, questions_dir, views_dir)

    decider_info = None
    if args.decider_url:
        decider_info = {
            "backend": args.decider_backend,
            "url": args.decider_url,
            "model": args.decider_model,
        }
        decider = create_decider(
            args.decider_backend,
            model=args.decider_model,
            base_url=args.decider_url,
            timeout=args.decider_timeout,
        )
        try:
            warnings += _ask_decider(decider, question_runs, args.progress)
            _evaluate_activations(question_runs)
        except DeciderUnavailable as ex:
            print(
                f"aaslint: decider at {args.decider_url} is not reachable: {ex}",
                file=sys.stderr,
            )
            return 2
        finally:
            decider.close()

    if args.run:
        run_dir = _write_run_artifacts(
            runs_dir=runs_dir,
            aas_file=aas_file,
            model=model,
            element_runs=element_runs,
            question_runs=question_runs,
            warnings=warnings,
            decider_info=decider_info,
            corpus=corpus,
            identity=identity,
        )
        print(f"Run artifacts written to: {run_dir}")
    else:
        _print_default_report(
            aas_file, model, element_runs, question_runs, warnings, decider_info,
            corpus, identity,
        )

    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
