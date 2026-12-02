"""``aaslint runs``: list stored runs with the identity of what they used."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def read_run(run_dir: Path) -> dict[str, Any] | None:
    """The ``run`` header of a lint (summary.json) or bench (report.json) run.

    Runs written before the header existed get a minimal header.
    """
    for name, kind in (("summary.json", "lint"), ("report.json", "bench")):
        path = run_dir / name
        if path.exists():
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return None
            header = dict(doc.get("run") or {})
            header.setdefault("id", run_dir.name)
            header.setdefault("kind", kind)
            header.setdefault("corpus_id", doc.get("corpus_version"))
            header.setdefault("decider", doc.get("decider"))
            header.setdefault("input", doc.get("aas_file") or doc.get("benchmark_file"))
            header.setdefault("created", doc.get("created"))
            header["path"] = str(run_dir)
            return header
    return None


def list_runs(runs_dir: Path) -> list[dict[str, Any]]:
    runs = [r for d in sorted(runs_dir.iterdir()) if d.is_dir()
            for r in [read_run(d)] if r is not None] if runs_dir.exists() else []
    return sorted(runs, key=lambda r: (r.get("created") or "", r["id"]), reverse=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="aaslint runs", description="List stored runs")
    parser.add_argument("--runs-dir", default="runs")
    parser.add_argument("--tag", default=None, help="Only runs with this tag")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    runs = list_runs(Path(args.runs_dir))
    if args.tag:
        runs = [r for r in runs if r.get("tag") == args.tag]
    if args.json:
        print(json.dumps(runs, indent=2, ensure_ascii=False))
        return 0
    print(f"{'run':34s} {'kind':5s} {'tag':10s} {'questions/views':24s} {'decider':38s} input")
    for r in runs:
        decider = (r.get("decider") or {}).get("model") or "-"
        print(f"{r['id']:34s} {r['kind']:5s} {r.get('tag') or '-':10s} "
              f"{r.get('corpus_id') or '-':24s} {decider:38s} {r.get('input') or '-'}")
    if not runs:
        print("(no runs)")
    return 0
