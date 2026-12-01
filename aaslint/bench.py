"""``aaslint bench``: apply question sets to a labelled dataset and measure them.

A benchmark file maps the checks of a dataset to question sets::

    {
      "id": "aas-smt-semantic-quality",
      "root": "../data/aas-smt-semantic-quality/experiment_data",
      "positive": "unexpected",
      "negative": "expected",
      "exclude": ["all_joined_together"],
      "threshold": 0.5,
      "checks": {
        "concept_description_to_unit": {
          "question_set": "semantic.concept-description-to-unit",
          "categories": ["scale_mismatch", "semantic_mismatch"]
        }
      }
    }

Cases live at ``<root>/<check>/<positive|negative>/<case>/model.json``.
``positive`` cases contain the error, so a good question gives them a high
Activation score. Only the mapped question set is applied to a case; the
labels say nothing about the other question sets.

Per check the result reports ROC-AUC (threshold free: the probability that a
positive case scores higher than a negative one) and, at the fixed
``threshold``, balanced accuracy, recall and false positive rate. Scores of a
case with several candidates are combined with ``max``. The threshold is part
of the benchmark definition and is not tuned.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .decider import DeciderUnavailable, create_decider
from .model import AasModel


@dataclass
class Case:
    check: str
    label: str  # positive / negative folder name
    positive: bool
    name: str
    category: str
    path: Path
    score: float | None = None
    candidates: int = 0
    error: str | None = None
    question_runs: list[dict[str, Any]] = field(default_factory=list)


def load_benchmark(path: Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        bench = json.load(fh)
    for key in ("root", "checks"):
        if key not in bench:
            raise SystemExit(f"aaslint bench: {path}: missing {key!r}")
    bench.setdefault("id", path.stem)
    bench.setdefault("positive", "unexpected")
    bench.setdefault("negative", "expected")
    bench.setdefault("exclude", [])
    bench.setdefault("threshold", 0.5)
    bench["root_path"] = (path.parent / bench["root"]).resolve()
    return bench


def _category(name: str, prefixes: list[str]) -> str:
    for prefix in prefixes:
        if name == prefix or name.startswith(prefix + "_"):
            return prefix
    return name


def collect_cases(bench: dict[str, Any], checks: list[str] | None) -> list[Case]:
    cases: list[Case] = []
    selected = checks or list(bench["checks"])
    for check in selected:
        if check not in bench["checks"]:
            raise SystemExit(
                f"aaslint bench: unknown check {check!r} "
                f"(known: {', '.join(bench['checks'])})")
        prefixes = bench["checks"][check].get("categories", [])
        for label, positive in ((bench["positive"], True), (bench["negative"], False)):
            for model in sorted((bench["root_path"] / check / label).glob("*/model.json")):
                name = model.parent.name
                if name in bench["exclude"]:
                    continue
                cases.append(Case(check, label, positive, name,
                                  _category(name, prefixes), model))
    return cases


def run_cases(
    cases: list[Case],
    bench: dict[str, Any],
    questions: list[dict[str, Any]],
    views: dict,
    decider,
) -> list[str]:
    """Fill ``score``/``question_runs`` of every case. One isolated decider
    call per subquestion, exactly as in a normal lint run."""
    from .cli import (_ask_decider, _evaluate_activations, _generate,
                      _question_run_payload)

    by_id = {str(q.get("id")): q for q in questions}
    warnings: list[str] = []
    for i, case in enumerate(cases, start=1):
        qset_id = bench["checks"][case.check]["question_set"]
        qset = by_id.get(qset_id)
        if qset is None:
            case.error = f"question set {qset_id!r} not found"
            continue
        model = AasModel.load(case.path)
        _, qruns, gen_warnings = _generate(model, [qset], views)
        warnings += [f"{case.check}/{case.label}/{case.name}: {w}" for w in gen_warnings]
        case.candidates = len(qruns)
        if not qruns:
            case.error = "no candidate"
            continue
        if decider is not None:
            print(f"[{i}/{len(cases)}] {case.check}/{case.label}/{case.name}",
                  file=sys.stderr)
            warnings += _ask_decider(decider, qruns)
            _evaluate_activations(qruns)
            scores = [q.activation_result["value"] for q in qruns
                      if q.activation_result is not None]
            errors = [q.activation_error for q in qruns if q.activation_error]
            if scores:
                case.score = float(max(scores))
            else:
                case.error = errors[0] if errors else "no score"
        case.question_runs = [_question_run_payload(q, with_state=True) for q in qruns]
    return warnings


def roc_auc(pos: list[float], neg: list[float]) -> float | None:
    if not pos or not neg:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def metrics(cases: list[Case], threshold: float) -> dict[str, Any]:
    scored = [c for c in cases if c.score is not None]
    pos = [c.score for c in scored if c.positive]
    neg = [c.score for c in scored if not c.positive]
    tp = sum(s >= threshold for s in pos)
    fp = sum(s >= threshold for s in neg)
    recall = tp / len(pos) if pos else None
    fpr = fp / len(neg) if neg else None
    balanced = (recall + (1 - fpr)) / 2 if pos and neg else None
    return {
        "cases": len(cases),
        "scored": len(scored),
        "failed": len(cases) - len(scored),
        "positives": len(pos),
        "negatives": len(neg),
        "roc_auc": roc_auc(pos, neg),
        "threshold": threshold,
        "recall": recall,
        "false_positive_rate": fpr,
        "balanced_accuracy": balanced,
    }


def report(cases: list[Case], bench: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"benchmark": bench["id"], "checks": {}}
    for check in dict.fromkeys(c.check for c in cases):
        mine = [c for c in cases if c.check == check]
        categories: dict[str, dict[str, Any]] = {}
        for c in mine:
            key = f"{c.label}/{c.category}"
            cat = categories.setdefault(key, {"cases": 0, "flagged": 0, "scores": []})
            cat["cases"] += 1
            if c.score is not None:
                cat["scores"].append(c.score)
                cat["flagged"] += c.score >= bench["threshold"]
        for cat in categories.values():
            scores = cat.pop("scores")
            cat["mean_score"] = sum(scores) / len(scores) if scores else None
        out["checks"][check] = {
            "question_set": bench["checks"][check]["question_set"],
            **metrics(mine, bench["threshold"]),
            "categories": categories,
        }
    return out


def _fmt(value: Any) -> str:
    return "   -" if value is None else f"{value:.2f}"


def print_table(rep: dict[str, Any]) -> None:
    print(f"benchmark {rep['benchmark']}, questions/views version {rep.get('corpus_version')}")
    print(f"{'check':38s} {'pos':>4s} {'neg':>4s} {'fail':>4s} {'AUC':>5s} "
          f"{'bal.acc':>7s} {'recall':>6s} {'FPR':>5s}")
    for check, m in rep["checks"].items():
        print(f"{check:38s} {m['positives']:4d} {m['negatives']:4d} {m['failed']:4d} "
              f"{_fmt(m['roc_auc']):>5s} {_fmt(m['balanced_accuracy']):>7s} "
              f"{_fmt(m['recall']):>6s} {_fmt(m['false_positive_rate']):>5s}")
    for check, m in rep["checks"].items():
        print(f"\n{check} (threshold {m['threshold']}): flagged / cases, mean score")
        for key, cat in sorted(m["categories"].items()):
            print(f"  {key:60s} {cat['flagged']:3d} / {cat['cases']:<3d} "
                  f"{_fmt(cat['mean_score'])}")


def _write(run_dir: Path, cases: list[Case], rep: dict[str, Any],
           meta: dict[str, Any], warnings: list[str]) -> None:
    for c in cases:
        target = run_dir / "cases" / c.check / c.label / f"{c.name}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "w", encoding="utf-8") as fh:
            json.dump({
                "corpus_version": meta.get("corpus_version"),
                "check": c.check, "label": c.label, "positive": c.positive,
                "case": c.name, "category": c.category, "model": str(c.path),
                "score": c.score, "candidates": c.candidates, "error": c.error,
                "question_runs": c.question_runs,
            }, fh, indent=2, ensure_ascii=False)
    with open(run_dir / "report.json", "w", encoding="utf-8") as fh:
        json.dump({**meta, "warnings": warnings, **rep}, fh, indent=2, ensure_ascii=False)


def _git_state() -> dict[str, Any]:
    import subprocess

    def git(*args: str) -> str | None:
        try:
            return subprocess.run(["git", *args], capture_output=True, text=True,
                                  check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return None

    commit = git("rev-parse", "HEAD")
    dirty = git("status", "--porcelain", "--", "questions", "views", "benchmarks")
    return {"commit": commit, "questions_or_views_modified": bool(dirty) if dirty is not None else None}


def _fingerprints(bench: dict[str, Any], questions: list[dict[str, Any]],
                  checks: list[str], views_dir: Path) -> dict[str, Any]:
    """sha256 of every question set and view a benchmark run used, so a
    result can be tied to the exact version of the questions."""
    import hashlib

    def digest(obj: Any) -> str:
        data = json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()
        return hashlib.sha256(data).hexdigest()[:16]

    by_id = {str(q.get("id")): q for q in questions}
    out: dict[str, Any] = {}
    for check in checks:
        qid = bench["checks"][check]["question_set"]
        qset = by_id.get(qid)
        if qset is None:
            continue
        clean = {k: v for k, v in qset.items() if k != "__file__"}
        views = {}
        for sub in qset.get("questions", []):
            vid = sub.get("view")
            path = views_dir / f"{vid}.json"
            if vid and path.exists():
                views[vid] = digest(json.loads(path.read_text(encoding="utf-8")))
        out[qid] = {"file": qset.get("__file__"), "sha256": digest(clean), "views": views}
    return out


def main(argv: list[str]) -> int:
    from .cli import _load_questions, _load_views

    parser = argparse.ArgumentParser(
        prog="aaslint bench",
        description="Apply question sets to a labelled dataset and report metrics",
    )
    parser.add_argument("benchmark", help="Benchmark file, e.g. benchmarks/aas-smt-semantic-quality.json")
    parser.add_argument("--check", action="append", metavar="NAME",
                        help="Only this check (repeatable)")
    parser.add_argument("--questions-dir", default="questions")
    parser.add_argument("--views-dir", default="views")
    parser.add_argument("--runs-dir", default="runs")
    parser.add_argument("--decider-url", default=None,
                        help="Decider server; without it only coverage is checked")
    parser.add_argument("--decider-model", default="strands-decider-2B-qwen3.5-v1-2610")
    parser.add_argument("--decider-backend", default="systemone")
    parser.add_argument("--decider-timeout", type=float, default=120.0)
    parser.add_argument("--json", action="store_true", help="Print the report as JSON")
    args = parser.parse_args(argv)

    bench = load_benchmark(Path(args.benchmark))
    cases = collect_cases(bench, args.check)
    views, view_warnings = _load_views(Path(args.views_dir))
    questions, question_warnings = _load_questions(Path(args.questions_dir))
    warnings = view_warnings + question_warnings
    from .versioning import corpus_version

    corpus = corpus_version(questions, views.values())
    if corpus["problem"]:
        warnings.append(f"questions/views version: {corpus['problem']}")

    decider = None
    if args.decider_url:
        decider = create_decider(args.decider_backend, model=args.decider_model,
                                 base_url=args.decider_url, timeout=args.decider_timeout)
    try:
        warnings += run_cases(cases, bench, questions, views, decider)
    except DeciderUnavailable as ex:
        print(f"aaslint bench: decider at {args.decider_url} is not reachable: {ex}",
              file=sys.stderr)
        return 2
    finally:
        if decider is not None:
            decider.close()

    if decider is None:
        # coverage only: does every case yield exactly one candidate?
        problems = [c for c in cases if c.candidates != 1]
        print(f"{len(cases)} cases, {len(cases) - len(problems)} with exactly one candidate")
        for c in problems:
            print(f"  {c.check}/{c.label}/{c.name}: {c.candidates} candidates"
                  + (f" ({c.error})" if c.error else ""))
        for w in warnings:
            print(f"warning: {w}", file=sys.stderr)
        print("no --decider-url given: no decider calls, no metrics")
        return 1 if problems else 0

    rep = report(cases, bench)
    meta = {
        "created": datetime.now().isoformat(timespec="seconds"),
        "benchmark_file": args.benchmark,
        "corpus_version": corpus["version"],
        "corpus": corpus,
        "git": _git_state(),
        "question_sets": _fingerprints(bench, questions,
                                       list(dict.fromkeys(c.check for c in cases)),
                                       Path(args.views_dir)),
        "decider": {"backend": args.decider_backend, "url": args.decider_url,
                    "model": args.decider_model},
    }
    run_dir = Path(args.runs_dir) / f"bench-{datetime.now():%Y%m%d-%H%M%S}"
    run_dir.mkdir(parents=True, exist_ok=False)
    _write(run_dir, cases, rep, meta, warnings)

    rep["corpus_version"] = corpus["version"]
    if args.json:
        print(json.dumps({**meta, "warnings": warnings, **rep}, indent=2, ensure_ascii=False))
    else:
        print_table(rep)
        for w in warnings:
            print(f"warning: {w}", file=sys.stderr)
        print(f"\nartifacts: {run_dir}")
    return 0
