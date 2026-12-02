"""``aaslint compare RUN_A RUN_B``: what changed between two runs, and how the
scores moved.

Typical use: run the released questions and a test variant (``--tag``) on the
same input, then compare. The output shows

* both run identities (tag, questions/views id, decider),
* per question set: which subquestions, criteria, formulas or views differ,
* lint runs: score A, score B and delta per (question set, candidate),
* bench runs: metrics per check side by side and the cases that moved most.

Comparing two bench runs of a benchmark with ``"role": "test"`` is refused:
choosing a variant by its test-set results would be tuning on the test set.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .runs import read_run


class CompareError(Exception):
    pass


def _load_question_runs(run_dir: Path, kind: str) -> list[dict[str, Any]]:
    """All stored question runs, each with a ``key`` identifying the candidate."""
    out = []
    if kind == "lint":
        for path in sorted((run_dir / "questions").glob("*/*.json")):
            q = json.loads(path.read_text(encoding="utf-8"))
            q["key"] = q["candidate_id"]
            out.append(q)
    else:
        for path in sorted((run_dir / "cases").glob("*/*/*.json")):
            case = json.loads(path.read_text(encoding="utf-8"))
            for q in case.get("question_runs", []):
                q["key"] = f"{case['check']}/{case['label']}/{case['case']}"
                out.append(q)
    return out


def _definitions(qruns: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """``{question set: {"formula", "subquestions": {id: {...}}}}`` as asked."""
    defs: dict[str, dict[str, Any]] = {}
    for q in qruns:
        d = defs.setdefault(q["question_set_id"], {"formula": None, "subquestions": {}})
        if d["formula"] is None and q.get("activation"):
            d["formula"] = q["activation"].get("formula")
        for sq in q.get("subquestions", []):
            d["subquestions"].setdefault(sq["subquestion_id"], {
                "view": sq.get("view_id"),
                "name": sq.get("question_name"),
                "question": sq.get("question"),
            })
    return defs


def _text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _excerpts(a: Any, b: Any, limit: int = 160) -> tuple[str, str]:
    """Both texts cut to ``limit`` chars around their first difference."""
    ta, tb = _text(a), _text(b)
    i = 0
    while i < min(len(ta), len(tb)) and ta[i] == tb[i]:
        i += 1
    start = max(0, i - 40)

    def cut(t: str) -> str:
        part = t[start:start + limit]
        return ("…" if start else "") + part + ("…" if start + limit < len(t) else "")

    return cut(ta), cut(tb)


def diff_definitions(a: dict[str, Any], b: dict[str, Any],
                     fp_a: dict[str, Any], fp_b: dict[str, Any]) -> dict[str, list[str]]:
    """Human-readable changes per question set (empty list = identical)."""
    changes: dict[str, list[str]] = {}
    for qset in sorted(set(a) | set(b)):
        lines: list[str] = []
        if qset not in a:
            changes[qset] = ["only in B"]
            continue
        if qset not in b:
            changes[qset] = ["only in A"]
            continue
        da, db = a[qset], b[qset]
        if da["formula"] != db["formula"]:
            lines.append(f"Activation: {da['formula']!r} -> {db['formula']!r}")
        for sid in sorted(set(da["subquestions"]) | set(db["subquestions"])):
            sa, sb = da["subquestions"].get(sid), db["subquestions"].get(sid)
            if sa is None:
                lines.append(f"#{sid}: added")
                continue
            if sb is None:
                lines.append(f"#{sid}: removed")
                continue
            if sa["view"] != sb["view"]:
                lines.append(f"#{sid}: view {sa['view']} -> {sb['view']}")
            if sa["name"] != sb["name"]:
                lines.append(f"#{sid}: name {sa['name']} -> {sb['name']}")
            qa, qb = sa["question"] or {}, sb["question"] or {}
            for key in sorted(set(qa) | set(qb)):
                if qa.get(key) != qb.get(key):
                    ea, eb = _excerpts(qa.get(key), qb.get(key))
                    lines.append(f"#{sid} {key}:\n      A: {ea}\n      B: {eb}")
        va = (fp_a.get(qset) or {}).get("views", {})
        vb = (fp_b.get(qset) or {}).get("views", {})
        for vid in sorted(set(va) & set(vb)):
            if va[vid] != vb[vid]:
                lines.append(f"view {vid}: pattern changed")
        changes[qset] = lines
    return changes


def _scores(qruns: list[dict[str, Any]]) -> dict[tuple[str, str], float | None]:
    out = {}
    for q in qruns:
        act = q.get("activation") or {}
        value = act.get("value")
        out[(q["question_set_id"], q["key"])] = (
            float(value) if isinstance(value, (int, float)) else None)
    return out


def _benchmark_role(run_dir: Path, header: dict[str, Any]) -> str:
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    role = report.get("benchmark_role") or header.get("benchmark_role")
    if role:
        return role
    bench_file = report.get("benchmark_file")
    if bench_file and Path(bench_file).exists():
        return json.loads(Path(bench_file).read_text(encoding="utf-8")).get("role", "dev")
    return "unknown"


def compare(run_a: Path, run_b: Path, allow_test_set: bool = False) -> dict[str, Any]:
    ha, hb = read_run(run_a), read_run(run_b)
    for path, header in ((run_a, ha), (run_b, hb)):
        if header is None:
            raise CompareError(f"{path} is not a run folder (no summary.json or report.json)")
    if ha["kind"] != hb["kind"]:
        raise CompareError(f"cannot compare a {ha['kind']} run with a {hb['kind']} run")
    kind = ha["kind"]

    notes: list[str] = []
    if kind == "bench":
        roles = {_benchmark_role(run_a, ha), _benchmark_role(run_b, hb)}
        if roles & {"test", "unknown"}:
            if not allow_test_set:
                raise CompareError(
                    "both runs belong to a benchmark with role 'test'. Choosing a "
                    "variant by its test-set results is tuning on the test set; compare "
                    "variants on a dev benchmark or on unlabelled models instead. "
                    "Use --allow-test-set to compare anyway.")
            notes.append("TEST SET compared on purpose (--allow-test-set): do not pick "
                         "a variant from these numbers")
        ra = json.loads((run_a / "report.json").read_text(encoding="utf-8"))
        rb = json.loads((run_b / "report.json").read_text(encoding="utf-8"))
        if ra.get("benchmark_file") != rb.get("benchmark_file"):
            notes.append("the runs use different benchmark files")
    elif ha.get("input") != hb.get("input"):
        notes.append(f"the runs lint different models: {ha.get('input')} vs {hb.get('input')}")
    if (ha.get("decider") or {}).get("model") != (hb.get("decider") or {}).get("model"):
        notes.append("the runs use different decider models; score changes are not "
                     "caused by the questions alone")

    qa, qb = _load_question_runs(run_a, kind), _load_question_runs(run_b, kind)
    changes = diff_definitions(_definitions(qa), _definitions(qb),
                               ha.get("fingerprints") or {}, hb.get("fingerprints") or {})
    sa, sb = _scores(qa), _scores(qb)
    rows = []
    for key in sorted(set(sa) | set(sb)):
        a, b = sa.get(key), sb.get(key)
        delta = b - a if a is not None and b is not None else None
        rows.append({"question_set_id": key[0], "candidate": key[1],
                     "a": a, "b": b, "delta": delta})
    rows.sort(key=lambda r: -abs(r["delta"]) if r["delta"] is not None else 1)

    result: dict[str, Any] = {"a": ha, "b": hb, "kind": kind, "notes": notes,
                              "changes": changes, "scores": rows}
    if kind == "bench":
        result["metrics"] = {
            check: {"a": ra["checks"].get(check), "b": rb["checks"].get(check)}
            for check in sorted(set(ra.get("checks", {})) | set(rb.get("checks", {})))
        }
    return result


def _f(v: Any) -> str:
    return "    -" if v is None else f"{v:5.2f}"


def print_text(res: dict[str, Any], top: int) -> None:
    a, b = res["a"], res["b"]
    print(f"{'':6s}{'run':34s} {'tag':10s} {'questions/views':24s} decider")
    for label, h in (("A", a), ("B", b)):
        print(f"  {label}:  {h['id']:34s} {h.get('tag') or '-':10s} "
              f"{h.get('corpus_id') or '-':24s} {(h.get('decider') or {}).get('model') or '-'}")
    for note in res["notes"]:
        print(f"  ! {note}")

    print("\nwhat changed")
    for qset, lines in res["changes"].items():
        if lines:
            print(f"  {qset}")
            for line in lines:
                print(f"    {line}")
    if not any(res["changes"].values()):
        print("  questions, formulas and views are identical")

    if res["kind"] == "bench":
        print(f"\n{'check':38s} {'AUC A':>6s} {'AUC B':>6s} {'bal A':>6s} {'bal B':>6s} "
              f"{'rec A':>6s} {'rec B':>6s} {'FPR A':>6s} {'FPR B':>6s}")
        for check, m in res["metrics"].items():
            ma, mb = m["a"] or {}, m["b"] or {}
            print(f"{check:38s} " + " ".join(
                f"{_f(x.get(k)):>6s}" for k in ("roc_auc", "balanced_accuracy",
                                                  "recall", "false_positive_rate")
                for x in (ma, mb)))

    print(f"\nscores (largest changes first, top {top})")
    print(f"  {'A':>5s} {'B':>5s} {'delta':>6s}  question set / candidate")
    for r in res["scores"][:top]:
        delta = "     -" if r["delta"] is None else f"{r['delta']:+6.2f}"
        print(f"  {_f(r['a'])} {_f(r['b'])} {delta}  {r['question_set_id']} / {r['candidate']}")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="aaslint compare",
        description="Compare two runs: changed questions/views and score differences",
    )
    parser.add_argument("run_a", help="Run folder A, e.g. runs/20261201-101500")
    parser.add_argument("run_b", help="Run folder B, e.g. runs/20261201-103000-scale")
    parser.add_argument("--top", type=int, default=20, help="Score rows to show (text output)")
    parser.add_argument("--allow-test-set", action="store_true",
                        help="Compare bench runs of a test benchmark anyway")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        res = compare(Path(args.run_a), Path(args.run_b), args.allow_test_set)
    except CompareError as ex:
        print(f"aaslint compare: {ex}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print_text(res, args.top)
    return 0
