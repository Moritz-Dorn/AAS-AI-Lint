"""One shared version for the whole question and view set.

Every file in ``questions/`` and ``views/`` carries ``"version": "X.Y.Z"`` as
header right after ``$schema``. All files must have the same version; it is
written into every run log so a result can always be tied to the questions
and views that produced it.

    aaslint set-version 0.2.0      # bump all files at once

``set-version`` is meant for release pipelines, not for contributors: when a
question or view is added or changed, the files keep the current version.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Iterable

VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
_SCHEMA_LINE = re.compile(r'^(\s*)"\$schema"\s*:\s*"[^"]*"\s*,\s*$', re.M)


def corpus_files(questions_dir: Path, views_dir: Path) -> list[Path]:
    files: list[Path] = []
    for d in (questions_dir, views_dir):
        files += sorted(d.glob("*.json")) + sorted(d.glob("*.json.template"))
    return files


def summarize(versions: dict[str, str | None]) -> dict[str, Any]:
    """``{"version": shared or None, "files": {...}, "problem": text or None}``."""
    distinct = sorted({v for v in versions.values() if v}, key=str)
    missing = sorted(name for name, v in versions.items() if not v)
    problem = None
    if missing:
        problem = f"no version header in: {', '.join(missing)}"
    elif len(distinct) > 1:
        problem = f"mixed versions {', '.join(distinct)}"
    shared = distinct[0] if len(distinct) == 1 and not missing else None
    return {"version": shared, "files": versions, "problem": problem}


def corpus_version(questions: Iterable[dict[str, Any]], views: Iterable[Any]) -> dict[str, Any]:
    """Version summary of loaded question dicts and :class:`View` objects."""
    versions: dict[str, str | None] = {}
    for q in questions:
        versions[f"questions/{q.get('__file__', q.get('id'))}"] = q.get("version")
    for v in views:
        versions[f"views/{v.id}.json"] = v.version
    return summarize(versions)


def _top_level_indent(text: str) -> str:
    """Indentation of the top-level keys (taken from the ``id`` line)."""
    m = re.search(r'^(\s*)"id"\s*:', text, re.M)
    return m.group(1) if m else "  "


def set_version(files: list[Path], version: str) -> list[Path]:
    """Write ``version`` into the header of every file.

    Only the top-level ``"version"`` line is touched (keys named ``version``
    inside a view pattern stay as they are); formatting is preserved.
    """
    if not VERSION_RE.match(version):
        raise ValueError(f"version must look like 1.2.3, got {version!r}")
    changed = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        indent = _top_level_indent(text)
        header = re.compile(
            rf'^{re.escape(indent)}"version"\s*:\s*"[^"]*"(\s*,?)[ \t]*$', re.M)
        has_header = "version" in json.loads(text)
        if has_header and header.search(text):
            new = header.sub(lambda m: f'{indent}"version": "{version}"{m.group(1)}',
                             text, count=1)
        else:
            m = _SCHEMA_LINE.search(text)
            pos = m.end() + 1 if m else text.index("{") + 2
            new = text[:pos] + f'{indent}"version": "{version}",\n' + text[pos:]
        doc = json.loads(new)  # never write a broken file
        if doc.get("version") != version:
            raise ValueError(f"{path}: could not set the version header")
        if new != text:
            path.write_text(new, encoding="utf-8")
            changed.append(path)
    return changed


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="aaslint set-version",
        description=(
            "Set the shared version header of all question and view files. "
            "For release pipelines only; contributors keep the current version."
        ),
    )
    parser.add_argument("version", help="New version, e.g. 0.2.0")
    parser.add_argument("--questions-dir", default="questions")
    parser.add_argument("--views-dir", default="views")
    args = parser.parse_args(argv)
    files = corpus_files(Path(args.questions_dir), Path(args.views_dir))
    try:
        changed = set_version(files, args.version)
    except ValueError as ex:
        print(f"aaslint set-version: {ex}")
        return 2
    print(f"version {args.version}: {len(changed)} of {len(files)} files changed")
    return 0
