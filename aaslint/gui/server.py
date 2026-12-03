"""``aaslint gui``: a small localhost web interface on top of the CLI.

The backend adds no linter logic. Every endpoint either calls the CLI
(``python -m aaslint … --json``, no shell) in the project folder or reads and
writes files that the CLI uses anyway. The page itself is static
(``static/``, vanilla JS, one module per tab).

Safety rules:

* binds to 127.0.0.1 and accepts only ``Host: 127.0.0.1|localhost:<port>``
  (no DNS rebinding);
* requests that change something need ``X-Aaslint: 1`` and a JSON body, so a
  foreign web page cannot send them from the browser;
* files are read only below the project folder and written only in
  ``questions/`` and ``views/`` (plus the GUI settings file); released files
  (no ``test-`` prefix) are only overwritten with explicit consent and never
  deleted;
* the settings file never stores keys or tokens.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from .jobs import JobBusy, Jobs

STATIC = Path(__file__).resolve().parent / "static"
SETTINGS_FILE = ".aaslint-gui.json"
CORPUS_DIRS = ("questions", "views")
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".cache",
             ".pytest_cache", "runs", "questions", "views", "schemas", "aaslint", "tests"}
TAG = re.compile(r"^[A-Za-z0-9_]+$")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
SECRET = re.compile(r"key|token|secret|password", re.IGNORECASE)
DEFAULT_SETTINGS = {
    "decider": {"url": "http://localhost:8000",
                "model": "strands-decider-2B-qwen3.5-v1-2610",
                "backend": "systemone", "timeout": 120},
    "last_file": None,
}


class ApiError(Exception):
    def __init__(self, message: str, status: int = HTTPStatus.BAD_REQUEST):
        super().__init__(message)
        self.status = status


def run_cli(root: Path, *args: str, timeout: float = 300) -> Any:
    """Run ``aaslint <args>`` in ``root`` and return its parsed JSON stdout.

    Exit code 1 means "findings" for some commands and still carries JSON;
    output that is not JSON is the CLI refusing: its message becomes the error.
    """
    try:
        proc = subprocess.run([sys.executable, "-m", "aaslint", *args], cwd=root,
                              capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ApiError(f"aaslint {args[0]}: no answer after {timeout:.0f} s",
                       HTTPStatus.GATEWAY_TIMEOUT) from None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        message = proc.stderr.strip() or proc.stdout.strip() or f"exit code {proc.returncode}"
        raise ApiError(message, HTTPStatus.UNPROCESSABLE_ENTITY) from None


@dataclass
class Request:
    root: Path
    query: dict[str, str]
    body: Any
    jobs: Jobs
    extra: dict[str, Any] = field(default_factory=dict)

    def q(self, name: str, required: bool = True) -> str | None:
        value = self.query.get(name)
        if value is None and isinstance(self.body, dict):
            value = self.body.get(name)
        if required and not value:
            raise ApiError(f"missing parameter {name!r}")
        return value


# -- paths ---------------------------------------------------------------------

def safe_path(root: Path, rel: str, dirs: tuple[str, ...] | None = None) -> Path:
    """``root/rel`` if it stays inside ``root`` (and inside one of ``dirs``)."""
    if not rel or Path(rel).is_absolute() or "\\" in rel:
        raise ApiError(f"not a relative path: {rel!r}", HTTPStatus.FORBIDDEN)
    path = (root / rel).resolve()
    if not path.is_relative_to(root):
        raise ApiError(f"path outside the project: {rel!r}", HTTPStatus.FORBIDDEN)
    if dirs is not None:
        top = path.relative_to(root).parts[:1]
        if not top or top[0] not in dirs:
            raise ApiError(f"only files in {', '.join(dirs)}/ are allowed here",
                           HTTPStatus.FORBIDDEN)
    return path


def rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def run_dir(req: Request) -> Path:
    run_id = req.q("id")
    if "/" in run_id or run_id.startswith("."):
        raise ApiError(f"not a run id: {run_id!r}")
    path = safe_path(req.root, f"runs/{run_id}", ("runs",))
    if not path.is_dir():
        raise ApiError(f"no run {run_id!r}", HTTPStatus.NOT_FOUND)
    return path


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as ex:
        raise ApiError(f"{path.name}: {ex}", HTTPStatus.UNPROCESSABLE_ENTITY) from None


def tag_args(tag: str | None) -> list[str]:
    return ["--tag", tag] if tag else []


# -- status, settings ------------------------------------------------------------

def api_status(req: Request) -> dict[str, Any]:
    """Version and tags of the question/view set, from ``aaslint check --json``."""
    res = run_cli(req.root, "check", "--json", *tag_args(req.q("tag", False)))
    return {k: res.get(k) for k in ("version", "tag", "tags", "errors", "warnings")}


def _load_settings(root: Path) -> dict[str, Any]:
    path = root / SETTINGS_FILE
    data = json.loads(json.dumps(DEFAULT_SETTINGS))
    if path.exists():
        stored = read_json(path)
        if isinstance(stored, dict):
            data["decider"].update(stored.get("decider") or {})
            data["last_file"] = stored.get("last_file")
    return data


def _no_secrets(obj: Any, where: str = "") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if SECRET.search(str(k)):
                raise ApiError(f"settings must not contain keys or tokens ({where}{k})")
            _no_secrets(v, f"{where}{k}.")


def api_get_settings(req: Request) -> dict[str, Any]:
    return _load_settings(req.root)


def api_put_settings(req: Request) -> dict[str, Any]:
    if not isinstance(req.body, dict):
        raise ApiError("expected a JSON object")
    _no_secrets(req.body)
    data = _load_settings(req.root)
    decider = req.body.get("decider")
    if decider is not None:
        if not isinstance(decider, dict):
            raise ApiError("decider must be an object")
        for k in ("url", "model", "backend"):
            if k in decider:
                data["decider"][k] = str(decider[k]).strip()
        if "timeout" in decider:
            try:
                data["decider"]["timeout"] = float(decider["timeout"])
            except (TypeError, ValueError):
                raise ApiError("timeout must be a number") from None
    if "last_file" in req.body:
        data["last_file"] = req.body["last_file"]
    (req.root / SETTINGS_FILE).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return data


def _decider_args(settings: dict[str, Any]) -> list[str]:
    d = settings["decider"]
    return ["--decider-url", d["url"], "--decider-model", d["model"],
            "--decider-backend", d["backend"], "--decider-timeout", str(d["timeout"])]


def api_decider_check(req: Request) -> dict[str, Any]:
    settings = _load_settings(req.root)
    return run_cli(req.root, "decider-check", *_decider_args(settings), "--json",
                   timeout=float(settings["decider"]["timeout"]) + 30)


# -- runs ------------------------------------------------------------------------

def api_runs(req: Request) -> list[dict[str, Any]]:
    return run_cli(req.root, "runs", "--json", *tag_args(req.q("tag", False)))


def _activation(q: dict[str, Any]) -> tuple[float | None, str | None]:
    act = q.get("activation") or {}
    value = act.get("value")
    errors = [act.get("error")] if act.get("error") else []
    errors += [f"#{sq.get('subquestion_id')}: {sq['error']}"
               for sq in q.get("subquestions", []) if sq.get("error")]
    return (float(value) if isinstance(value, (int, float)) else None,
            "; ".join(errors) or None)


def api_run(req: Request) -> dict[str, Any]:
    """Header of one run plus a compact index of all its results (file reads)."""
    path = run_dir(req)
    header = next((r for r in run_cli(req.root, "runs", "--json")
                   if r["id"] == path.name), {"id": path.name})
    out: dict[str, Any] = {"run": header, "rows": []}
    if (path / "summary.json").exists():
        summary = read_json(path / "summary.json")
        out["kind"] = "lint"
        out["warnings"] = summary.get("warnings", [])
        for f in sorted((path / "questions").glob("*/*.json")):
            q = read_json(f)
            score, error = _activation(q)
            out["rows"].append({"question_set_id": q.get("question_set_id"),
                                "candidate": q.get("candidate_id"),
                                "candidate_type": q.get("candidate_type"),
                                "score": score, "error": error, "path": rel(path, f)})
    elif (path / "report.json").exists():
        report = read_json(path / "report.json")
        out["kind"] = "bench"
        out["warnings"] = report.get("warnings", [])
        out["checks"] = report.get("checks", {})
        role = report.get("benchmark_role") or header.get("benchmark_role")
        bench_file = report.get("benchmark_file")
        if not role and bench_file and (req.root / bench_file).is_file():
            role = (read_json(req.root / bench_file) or {}).get("role", "dev")
        out["benchmark_role"] = role
        out["benchmark_file"] = bench_file
        for f in sorted((path / "cases").glob("*/*/*.json")):
            c = read_json(f)
            out["rows"].append({
                "check": c.get("check"), "label": c.get("label"),
                "positive": c.get("positive"), "category": c.get("category"),
                "candidate": c.get("case"), "score": c.get("score"),
                "error": c.get("error"),
                "question_set_id": (out["checks"].get(c.get("check")) or {}).get("question_set"),
                "path": rel(path, f)})
    else:
        raise ApiError(f"{path.name} is not a run folder", HTTPStatus.NOT_FOUND)
    return out


def api_run_file(req: Request) -> Any:
    base = run_dir(req)
    path = (base / req.q("path")).resolve()
    if not path.is_relative_to(base) or path.suffix != ".json" or not path.is_file():
        raise ApiError("no such result file", HTTPStatus.NOT_FOUND)
    return read_json(path)


def api_rescore(req: Request) -> Any:
    path = run_dir(req)
    header = next((r for r in run_cli(req.root, "runs", "--json")
                   if r["id"] == path.name), {})
    args = ["rescore", rel(req.root, path)]
    if req.q("question_set", False):
        args += ["--question-set", req.q("question_set")]
    if req.q("activation", False):
        args += ["--activation", req.q("activation")]
    # the run's own tag: its questions are the ones the stored answers belong to
    return run_cli(req.root, *args, *tag_args(header.get("tag")))


def api_compare(req: Request) -> Any:
    a = run_dir(Request(req.root, {"id": req.q("a")}, None, req.jobs))
    b = run_dir(Request(req.root, {"id": req.q("b")}, None, req.jobs))
    extra = ["--allow-test-set"] if req.q("allow_test_set", False) in ("1", "true", True) else []
    return run_cli(req.root, "compare", rel(req.root, a), rel(req.root, b), "--json", *extra)


# -- questions and views ---------------------------------------------------------

def _summary(root: Path, kind: str, path: Path) -> dict[str, Any]:
    from ..corpus import parse_variant

    tag, original = parse_variant(path) or (None, None)
    info: dict[str, Any] = {"kind": kind, "file": rel(root, path), "name": path.name,
                            "tag": tag, "variant_of": original}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(doc, dict):
            info.update(id=doc.get("id"), title=doc.get("title"), version=doc.get("version"))
        if original:
            info["variant_of"] = original if (path.parent / original).exists() else None
    except (OSError, json.JSONDecodeError) as ex:
        info["problem"] = str(ex)
    return info


def api_corpus(req: Request) -> dict[str, Any]:
    """Files loaded with the active tag, and all test variants present."""
    from ..corpus import corpus_files

    tag = req.q("tag", False) or None
    out: dict[str, Any] = {"tag": tag, "loaded": [], "variants": []}
    for kind, d in (("question", "questions"), ("view", "views")):
        directory = req.root / d
        if not directory.is_dir():
            continue
        try:
            loaded = corpus_files(directory, tag)
        except Exception as ex:  # noqa: BLE001 - unknown tag etc.
            raise ApiError(str(ex)) from None
        out["loaded"] += [_summary(req.root, kind, cf.path) for cf in loaded]
        out["variants"] += [_summary(req.root, kind, p)
                            for p in sorted(directory.glob("test-*.json"))]
        out.setdefault("templates", {})[kind] = (
            rel(req.root, directory / f"{kind}.json.template")
            if (directory / f"{kind}.json.template").exists() else None)
    return out


def _corpus_file(req: Request, name: str = "path") -> Path:
    path = safe_path(req.root, req.q(name), CORPUS_DIRS)
    if path.suffix != ".json" and not path.name.endswith(".json.template"):
        raise ApiError("only .json files")
    return path


def api_get_file(req: Request) -> dict[str, Any]:
    path = _corpus_file(req)
    if not path.is_file():
        raise ApiError("no such file", HTTPStatus.NOT_FOUND)
    return {"path": rel(req.root, path), "text": path.read_text(encoding="utf-8"),
            "released": not path.name.startswith("test-") and path.suffix == ".json"}


def _current_version(root: Path) -> str | None:
    return run_cli(root, "check", "--json").get("version")


def _check_file(root: Path, path: Path, tag: str | None) -> dict[str, Any]:
    from ..corpus import parse_variant

    variant = parse_variant(path)
    tag = variant[0] if variant else tag
    res = run_cli(root, "check", "--json", *tag_args(tag))
    mine = [f for f in res.get("findings", [])
            if Path(str(f.get("file", ""))).name == path.name]
    return {"tag": tag, "errors": res.get("errors"), "warnings": res.get("warnings"),
            "findings": mine, "other_findings": len(res.get("findings", [])) - len(mine)}


def api_put_file(req: Request) -> dict[str, Any]:
    path = _corpus_file(req)
    if path.suffix != ".json":
        raise ApiError("templates are not edited in the GUI")
    if not path.is_file():
        raise ApiError("no such file; create it with 'new' or 'variant' first",
                       HTTPStatus.NOT_FOUND)
    released = not path.name.startswith("test-")
    if released and req.body.get("allow_release") is not True:
        raise ApiError(f"{path.name} is a released file; create a test variant instead "
                       "or confirm editing the released file", HTTPStatus.CONFLICT)
    text = req.q("text")
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as ex:
        raise ApiError(f"not valid JSON: {ex}") from None
    if not isinstance(doc, dict):
        raise ApiError("the file must contain a JSON object")
    version = _current_version(req.root)
    if version and doc.get("version") != version:
        raise ApiError(f"the version header must stay {version!r}; only the release "
                       "pipeline changes it")
    path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
    return {"saved": rel(req.root, path),
            "check": _check_file(req.root, path, req.q("tag", False))}


def api_check_file(req: Request) -> dict[str, Any]:
    path = _corpus_file(req)
    return _check_file(req.root, path, req.q("tag", False))


def api_variant(req: Request) -> dict[str, Any]:
    src = _corpus_file(req)
    tag = req.q("tag")
    if not TAG.match(tag):
        raise ApiError("a tag may only contain letters, digits and _")
    if src.name.startswith("test-") or not src.is_file():
        raise ApiError("variants are made from released files")
    dst = src.parent / f"test-{tag}-{src.name}"
    if dst.exists():
        raise ApiError(f"{dst.name} exists already", HTTPStatus.CONFLICT)
    dst.write_bytes(src.read_bytes())
    return {"path": rel(req.root, dst), "tag": tag}


def api_new(req: Request) -> dict[str, Any]:
    kind, name = req.q("kind"), req.q("name")
    if kind not in ("question", "view"):
        raise ApiError("kind must be question or view")
    name = name.removesuffix(".json")
    if not NAME.match(name) or name.startswith("test-"):
        raise ApiError("name: letters, digits, '.', '-', '_' (no test- prefix; use a tag)")
    tag = req.q("tag", False) or None
    if tag and not TAG.match(tag):
        raise ApiError("a tag may only contain letters, digits and _")
    directory = req.root / ("questions" if kind == "question" else "views")
    template = directory / f"{kind}.json.template"
    doc = read_json(template)
    version = _current_version(req.root)
    if version:
        doc["version"] = version
    doc["id"] = name
    dst = directory / (f"test-{tag}-{name}.json" if tag else f"{name}.json")
    if dst.exists() or (tag and (directory / f"{name}.json").exists()):
        raise ApiError(f"{name}.json exists already; make a variant of it instead",
                       HTTPStatus.CONFLICT)
    dst.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"path": rel(req.root, dst)}


def api_delete_file(req: Request) -> dict[str, Any]:
    path = _corpus_file(req)
    if not path.name.startswith("test-"):
        raise ApiError("the GUI deletes only test variants (test-*.json)", HTTPStatus.FORBIDDEN)
    if not path.is_file():
        raise ApiError("no such file", HTTPStatus.NOT_FOUND)
    path.unlink()
    return {"deleted": rel(req.root, path)}


# -- models ------------------------------------------------------------------------

def api_files(req: Request) -> dict[str, Any]:
    """``*.json`` files below the project folder (AAS models to open)."""
    needle = (req.q("q", False) or "").lower()
    limit = 2000
    found: list[str] = []
    truncated = False
    for dirpath, dirnames, filenames in os.walk(req.root):
        dirnames[:] = sorted(d for d in dirnames
                             if d not in SKIP_DIRS and not d.startswith("."))
        for f in sorted(filenames):
            if not f.endswith(".json") or f.startswith("."):
                continue
            path = rel(req.root, Path(dirpath) / f)
            if path.startswith("benchmarks/"):
                continue
            if needle and needle not in path.lower():
                continue
            if len(found) >= limit:
                truncated = True
                break
            found.append(path)
        if truncated:
            break
    return {"files": found, "truncated": truncated}


def _model_file(req: Request) -> str:
    path = safe_path(req.root, req.q("file"))
    if path.suffix != ".json" or not path.is_file():
        raise ApiError("no such .json file", HTTPStatus.NOT_FOUND)
    return rel(req.root, path)


def api_elements(req: Request) -> Any:
    args = ["view", _model_file(req)]
    if req.q("element", False):
        args.append(req.q("element"))
        if req.q("view", False):
            args.append(req.q("view"))
    return run_cli(req.root, *args, "--json", *tag_args(req.q("tag", False)))


def api_candidates(req: Request) -> dict[str, Any]:
    """Which question sets hit which candidate: the lint dry run (no decider)."""
    report = run_cli(req.root, _model_file(req), *tag_args(req.q("tag", False)))
    out: dict[str, list[dict[str, Any]]] = {}
    for q in report.get("question_runs", []):
        out.setdefault(q["candidate_id"], []).append({
            "question_set_id": q["question_set_id"],
            "subquestions": [{"id": sq["subquestion_id"], "name": sq["subquestion_name"],
                              "view": sq["view_id"], "question": sq["question_name"]}
                             for sq in q.get("subquestions", [])]})
    return {"candidates": out, "warnings": report.get("warnings", [])}


def api_benchmarks(req: Request) -> list[dict[str, Any]]:
    out = []
    for path in sorted((req.root / "benchmarks").glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as ex:
            out.append({"file": rel(req.root, path), "problem": str(ex)})
            continue
        out.append({"file": rel(req.root, path), "id": doc.get("id"),
                    "role": doc.get("role", "dev"),
                    "checks": {k: (v or {}).get("question_set")
                               for k, v in (doc.get("checks") or {}).items()}})
    return out


# -- jobs ------------------------------------------------------------------------

def _str_list(value: Any, what: str) -> list[str]:
    if value in (None, ""):
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ApiError(f"{what} must be a list of strings")
    return value


def api_start_job(req: Request) -> Any:
    body = req.body if isinstance(req.body, dict) else {}
    kind = body.get("kind")
    tag = body.get("tag") or None
    if tag and not TAG.match(tag):
        raise ApiError("a tag may only contain letters, digits and _")
    settings = _load_settings(req.root)
    if kind == "lint":
        args = [_model_file(Request(req.root, {"file": body.get("file") or ""}, None, req.jobs)),
                "--run", "--progress"]
        for q in _str_list(body.get("question_sets"), "question_sets"):
            args += ["--question-set", q]
        for c in _str_list(body.get("candidates"), "candidates"):
            args += ["--candidate", c]
        if body.get("lang"):
            args += ["--lang", str(body["lang"])]
        if body.get("with_decider"):
            args += _decider_args(settings)
    elif kind == "bench":
        bench = safe_path(req.root, body.get("benchmark") or "", ("benchmarks",))
        if not bench.is_file():
            raise ApiError("no such benchmark file", HTTPStatus.NOT_FOUND)
        args = ["bench", rel(req.root, bench), *_decider_args(settings)]
        for c in _str_list(body.get("checks"), "checks"):
            args += ["--check", c]
    else:
        raise ApiError("kind must be lint or bench")
    try:
        return req.jobs.start(kind, args + tag_args(tag))
    except JobBusy as ex:
        raise ApiError(str(ex), HTTPStatus.CONFLICT) from None


def api_job(req: Request) -> Any:
    return {"job": req.jobs.current()}


def api_cancel_job(req: Request) -> Any:
    return {"job": req.jobs.cancel()}


ROUTES: dict[tuple[str, str], Callable[[Request], Any]] = {
    ("GET", "status"): api_status,
    ("GET", "settings"): api_get_settings,
    ("PUT", "settings"): api_put_settings,
    ("POST", "decider-check"): api_decider_check,
    ("GET", "runs"): api_runs,
    ("GET", "run"): api_run,
    ("GET", "run/file"): api_run_file,
    ("POST", "rescore"): api_rescore,
    ("GET", "compare"): api_compare,
    ("GET", "corpus"): api_corpus,
    ("GET", "file"): api_get_file,
    ("PUT", "file"): api_put_file,
    ("DELETE", "file"): api_delete_file,
    ("POST", "check-file"): api_check_file,
    ("POST", "variant"): api_variant,
    ("POST", "new"): api_new,
    ("GET", "files"): api_files,
    ("GET", "elements"): api_elements,
    ("GET", "candidates"): api_candidates,
    ("GET", "benchmarks"): api_benchmarks,
    ("POST", "jobs"): api_start_job,
    ("GET", "jobs/current"): api_job,
    ("DELETE", "jobs/current"): api_cancel_job,
}


class Handler(BaseHTTPRequestHandler):
    root: Path = Path.cwd()  # set by make_server
    jobs: Jobs

    def log_message(self, fmt: str, *args: Any) -> None:  # keep the terminal quiet
        pass

    # -- responses -------------------------------------------------------
    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data: Any, status: int = HTTPStatus.OK) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def _static(self, name: str) -> None:
        path = (STATIC / name).resolve()
        if not path.is_relative_to(STATIC) or not path.is_file():
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
            return
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self._send(HTTPStatus.OK, path.read_bytes(), ctype)

    # -- checks ----------------------------------------------------------
    def _host_ok(self) -> bool:
        port = self.server.server_address[1]
        return self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _body(self) -> Any:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return None
        try:
            return json.loads(self.rfile.read(length))
        except json.JSONDecodeError:
            raise ApiError("the request body is not JSON") from None

    # -- routing ---------------------------------------------------------
    def _handle(self, method: str) -> None:
        if not self._host_ok():
            self._json({"error": "wrong Host header"}, HTTPStatus.FORBIDDEN)
            return
        url = urlparse(self.path)
        if method == "GET" and url.path == "/":
            self._static("index.html")
            return
        if method == "GET" and url.path.startswith("/static/"):
            self._static(url.path.removeprefix("/static/"))
            return
        route = ROUTES.get((method, url.path.removeprefix("/api/"))) \
            if url.path.startswith("/api/") else None
        if route is None:
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
            return
        if method != "GET":
            ctype = self.headers.get("Content-Type", "")
            if self.headers.get("X-Aaslint") != "1" or (
                    method in ("POST", "PUT") and not ctype.startswith("application/json")):
                self._json({"error": "missing X-Aaslint header or JSON content type"},
                           HTTPStatus.FORBIDDEN)
                return
        try:
            query = {k: v[-1] for k, v in parse_qs(url.query).items()}
            req = Request(self.root, query, self._body(), self.jobs)
            self._json(route(req))
        except ApiError as ex:
            self._json({"error": str(ex)}, ex.status)

    def do_GET(self) -> None:  # noqa: N802
        self._handle("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._handle("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._handle("PUT")

    def do_DELETE(self) -> None:  # noqa: N802
        self._handle("DELETE")


def make_server(root: Path, port: int) -> ThreadingHTTPServer:
    root = root.resolve()
    handler = type("BoundHandler", (Handler,), {"root": root, "jobs": Jobs(root)})
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="aaslint gui",
                                     description="Local web interface (127.0.0.1 only)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="Open the page in the browser")
    args = parser.parse_args(argv)

    root = Path.cwd()
    if not (root / "questions").is_dir():
        print("aaslint gui: run it in the project folder (no questions/ here)", file=sys.stderr)
        return 2
    try:
        server = make_server(root, args.port)
    except OSError as ex:
        print(f"aaslint gui: port {args.port}: {ex.strerror}", file=sys.stderr)
        return 2
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"aaslint gui on {url}  (Ctrl+C to stop)", flush=True)
    if args.open:
        import webbrowser

        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
