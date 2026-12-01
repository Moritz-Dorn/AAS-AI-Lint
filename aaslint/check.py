"""``aaslint check``: validate questions and views without loading a model.

Checks, per file:

* views: valid JSON, matches ``schemas/view.schema.json``, unique id, file
  name equals id, selector syntax of the pattern;
* questions: valid JSON, matches ``schemas/question.schema.json``, unique
  id, ``Candidate`` and ``Activation`` present, unique subquestion ids, every
  subquestion names exactly one question and references an existing view
  that applies to the ``Candidate`` type, and the ``Activation`` formula is
  valid (all subquestions referenced, labels exist).
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .activation import ActivationError, compile_activation
from .views import View, ViewError, load_view, pattern_problems, type_matches


@dataclass(frozen=True)
class Finding:
    level: str  # "error" | "warning"
    file: str
    message: str

    def __str__(self) -> str:
        return f"{self.level}: {self.file}: {self.message}"


def _read_json(path: Path, findings: list[Finding]) -> Any | None:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except json.JSONDecodeError as ex:
        findings.append(Finding("error", str(path), f"invalid JSON: {ex}"))
    except OSError as ex:
        findings.append(Finding("error", str(path), f"cannot read: {ex}"))
    return None


def _schema_findings(doc: Any, schema_path: Path, file: str) -> list[Finding]:
    try:
        import jsonschema
    except ImportError:  # pragma: no cover - declared dependency
        return [Finding("warning", file, "jsonschema not installed; schema check skipped")]
    try:
        with open(schema_path, encoding="utf-8") as fh:
            schema = json.load(fh)
    except (OSError, json.JSONDecodeError) as ex:
        return [Finding("warning", file, f"cannot load schema {schema_path}: {ex}")]
    validator = jsonschema.Draft202012Validator(schema)
    out = []
    for err in sorted(validator.iter_errors(doc), key=lambda e: list(e.absolute_path)):
        where = "/".join(str(p) for p in err.absolute_path) or "(top level)"
        out.append(Finding("error", file, f"schema: at {where}: {_short(err)}"))
    return out


def _short(err) -> str:
    # oneOf errors are long; the best-matching sub-error is more helpful.
    if err.context:
        import jsonschema

        types = sorted({
            e.validator_value for e in err.context
            if e.validator == "const" and list(e.relative_path) == ["type"]
        })
        given = err.instance.get("type") if isinstance(err.instance, dict) else None
        if types and given not in types:
            return f"type {given!r} must be one of: {', '.join(types)}"

        best = jsonschema.exceptions.best_match(err.context)
        where = "/".join(str(p) for p in best.relative_path)
        return f"{best.message}" + (f" (in {where})" if where else "")
    return err.message


def check_views(views_dir: Path, schemas_dir: Path) -> tuple[dict[str, View], list[Finding]]:
    findings: list[Finding] = []
    views: dict[str, View] = {}
    paths = sorted(views_dir.glob("*.json"))
    if not paths:
        findings.append(Finding("warning", str(views_dir), "no view files (*.json) found"))
    for path in paths:
        file = str(path)
        doc = _read_json(path, findings)
        if doc is None:
            continue
        findings += _schema_findings(doc, schemas_dir / "view.schema.json", file)
        try:
            view = load_view(path)
        except ViewError as ex:
            findings.append(Finding("error", file, str(ex).replace(f"{path}: ", "")))
            continue
        for problem in pattern_problems(view.pattern):
            findings.append(Finding("error", file, problem))
        if view.id in views:
            findings.append(Finding("error", file, f"duplicate view id {view.id!r}"))
            continue
        if path.stem != view.id:
            findings.append(Finding(
                "warning", file, f"file name should match the view id ({view.id}.json)"))
        views[view.id] = view
    return views, findings


def check_questions(
    questions_dir: Path, schemas_dir: Path, views: dict[str, View]
) -> list[Finding]:
    findings: list[Finding] = []
    seen_ids: set[str] = set()
    paths = sorted(questions_dir.glob("*.json"))
    if not paths:
        findings.append(Finding("warning", str(questions_dir), "no question files (*.json) found"))
    for path in paths:
        file = str(path)
        doc = _read_json(path, findings)
        if doc is None:
            continue
        findings += _schema_findings(doc, schemas_dir / "question.schema.json", file)
        if not isinstance(doc, dict):
            continue

        qid = doc.get("id")
        if qid in seen_ids:
            findings.append(Finding("error", file, f"duplicate question id {qid!r}"))
        seen_ids.add(qid)

        candidate = doc.get("Candidate")
        if not candidate:
            findings.append(Finding("error", file, "missing 'Candidate' (element type to examine)"))
        if not doc.get("Activation"):
            findings.append(Finding("error", file, "missing 'Activation' formula"))
        requires = doc.get("Requires") or []
        for i, sel in enumerate(requires if isinstance(requires, list) else []):
            if not (isinstance(sel, str) and sel.startswith("$")):
                findings.append(Finding("error", file, f"Requires[{i}]: must be a selector like '$.valueType'"))
                continue
            for problem in pattern_problems(sel, f"Requires[{i}]"):
                findings.append(Finding("error", file, problem))

        subquestions: dict[str, dict[str, Any]] = {}
        for i, subq in enumerate(doc.get("questions") or []):
            if not isinstance(subq, dict):
                continue
            sid = str(subq.get("id", f"[{i}]"))
            where = f"subquestion #{sid}"
            if sid in subquestions:
                findings.append(Finding("error", file, f"{where}: duplicate subquestion id"))
            qdef = subq.get("question")
            if not (isinstance(qdef, dict) and len(qdef) == 1):
                findings.append(Finding(
                    "error", file, f"{where}: 'question' must contain exactly one named question"))
                body: dict[str, Any] = {}
            else:
                body = next(iter(qdef.values()))
                if not isinstance(body, dict):
                    body = {}
            subquestions[sid] = body

            view_id = (subq.get("view") or "").strip()
            if not view_id:
                findings.append(Finding("error", file, f"{where}: no 'view' given"))
                continue
            view = views.get(view_id)
            if view is None:
                findings.append(Finding("error", file, f"{where}: unknown view {view_id!r}"))
                continue
            if candidate and not type_matches(candidate, view.elementtype):
                narrower = [t for t in view.elementtype if type_matches(t, (candidate,))]
                if narrower:
                    findings.append(Finding(
                        "warning", file,
                        f"{where}: view {view_id!r} only applies to {', '.join(narrower)}; "
                        f"other {candidate} candidates will be skipped"))
                else:
                    findings.append(Finding(
                        "error", file,
                        f"{where}: view {view_id!r} applies to {', '.join(view.elementtype)}, "
                        f"not to Candidate {candidate!r}"))

        if doc.get("Activation"):
            try:
                compile_activation(doc["Activation"], subquestions)
            except ActivationError as ex:
                findings.append(Finding("error", file, f"Activation: {ex}"))
    return findings


def check_versions(questions_dir: Path, views_dir: Path) -> list[Finding]:
    """All question and view files must share one version header."""
    from .versioning import summarize

    versions: dict[str, str | None] = {}
    for d in (questions_dir, views_dir):
        for path in sorted(d.glob("*.json")):
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue  # reported elsewhere
            if isinstance(doc, dict):
                versions[str(path)] = doc.get("version")
    if not versions:
        return []
    summary = summarize(versions)
    if summary["version"] is not None:
        return []
    by_version: dict[str, list[str]] = {}
    for name, v in versions.items():
        by_version.setdefault(v or "(none)", []).append(Path(name).name)
    detail = "; ".join(f"{v}: {', '.join(sorted(n))}" for v, n in sorted(by_version.items()))
    return [Finding("error", f"{questions_dir} + {views_dir}",
                    "all questions and views must share one version "
                    f"(use 'aaslint set-version X.Y.Z'); found {detail}")]


def check(questions_dir: Path, views_dir: Path, schemas_dir: Path) -> list[Finding]:
    views, findings = check_views(views_dir, schemas_dir)
    findings += check_questions(questions_dir, schemas_dir, views)
    return findings + check_versions(questions_dir, views_dir)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="aaslint check",
        description="Validate question and view files (no model, no decider)",
    )
    parser.add_argument("--questions-dir", default="questions")
    parser.add_argument("--views-dir", default="views")
    parser.add_argument("--schemas-dir", default="schemas")
    parser.add_argument("--json", action="store_true", help="Print findings as JSON")
    args = parser.parse_args(argv)

    findings = check(Path(args.questions_dir), Path(args.views_dir), Path(args.schemas_dir))
    errors = sum(f.level == "error" for f in findings)
    warnings = len(findings) - errors
    if args.json:
        print(json.dumps({"errors": errors, "warnings": warnings,
                          "findings": [asdict(f) for f in findings]}, indent=2))
    else:
        for f in findings:
            print(f)
        print(f"{errors} error(s), {warnings} warning(s)")
    return 1 if errors else 0
