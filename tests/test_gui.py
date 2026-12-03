import json
import shutil
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from aaslint.gui.server import make_server

ROOT = Path(__file__).resolve().parents[1]
MODEL = {"submodels": [{
    "modelType": "Submodel", "id": "urn:sm", "idShort": "Sm",
    "submodelElements": [
        {"modelType": "SubmodelElementCollection", "idShort": name,
         "value": [{"modelType": "Property", "idShort": "P", "valueType": "xs:string"}]}
        for name in ("A", "B")]}]}


class FakeDecider(BaseHTTPRequestHandler):
    """Answers /v1/systemone like strands-decider: noul 0.7, choice = first label."""

    def log_message(self, *args):
        pass

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ((name, q),) = body["questions"].items()
        if q["type"] == "noul":
            answer = {"type": "noul", "noul": 0.7}
        else:
            labels = list(q["criteria"])
            answer = {"type": q["type"], q["type"]: labels[0] if q["type"] == "choice" else 1,
                      "confidence": 0.6,
                      "probabilities": {l: 1 / len(labels) for l in labels}}
        data = json.dumps({"model": body["model"], "usage": {},
                           "answers": {name: answer}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def _serve(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def root(tmp_path):
    for d in ("questions", "views", "schemas", "benchmarks"):
        shutil.copytree(ROOT / d, tmp_path / d, ignore=shutil.ignore_patterns("test-*"))
    (tmp_path / "model.json").write_text(json.dumps(MODEL), encoding="utf-8")
    run = tmp_path / "runs" / "20261201-101500-x"
    (run / "questions" / "qs").mkdir(parents=True)
    (run / "summary.json").write_text(json.dumps({"run": {
        "id": run.name, "kind": "lint", "tag": "x", "corpus_id": "0.1.0+test.x",
        "created": "2026-12-01T10:15:00"}}), encoding="utf-8")
    (run / "questions" / "qs" / "Sm.A.json").write_text(json.dumps({
        "question_set_id": "qs", "candidate_id": "Sm.A",
        "activation": {"formula": "#1", "terms": {}, "value": 0.4, "error": None},
        "subquestions": [{"subquestion_id": "1", "error": "boom"}]}), encoding="utf-8")
    return tmp_path


@pytest.fixture
def gui(root):
    server = _serve(make_server(root, 0))
    yield Client(server.server_address[1])
    server.shutdown()
    server.server_close()


class Client:
    def __init__(self, port):
        self.base = f"http://127.0.0.1:{port}"

    def call(self, method, path, body=None, headers=None):
        hdrs = {"X-Aaslint": "1", "Content-Type": "application/json"} if method != "GET" else {}
        hdrs.update(headers or {})
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=120) as res:
                raw, status, ctype = res.read(), res.status, res.headers.get("Content-Type")
        except urllib.error.HTTPError as ex:
            raw, status, ctype = ex.read(), ex.code, ex.headers.get("Content-Type")
        return status, (json.loads(raw) if ctype == "application/json" else raw)

    def get(self, path, **kw):
        return self.call("GET", path, **kw)


# -- page and safety ------------------------------------------------------------

def test_page_and_static_files(gui):
    status, body = gui.get("/")
    assert status == 200 and b"aaslint" in body
    for f in ("app.js", "ui.js", "result.js", "style.css", "tabs/runs.js", "tabs/editor.js",
              "tabs/model.js", "tabs/decider.js", "tabs/start.js", "tabs/compare.js"):
        assert gui.get("/static/" + f)[0] == 200, f


def test_static_cannot_leave_its_folder(gui):
    for path in ("/static/../server.py", "/static/%2e%2e/server.py", "/static/../../cli.py"):
        assert gui.get(path)[0] == 404


def test_wrong_host_is_refused(gui):
    assert gui.get("/api/status", headers={"Host": "evil.example:80"})[0] == 403


def test_writes_need_the_header_and_json(gui):
    body = {"path": "questions/enum.json", "tag": "x"}
    assert gui.call("POST", "/api/variant", body, headers={"X-Aaslint": ""})[0] == 403
    assert gui.call("POST", "/api/variant", body,
                    headers={"Content-Type": "text/plain"})[0] == 403


def test_paths_must_stay_inside(gui):
    for p in ("../etc/passwd", "/etc/passwd", "questions/../../x.json", "runs/x.json"):
        assert gui.get(f"/api/file?path={p}")[0] == 403, p
    assert gui.get("/api/run?id=../questions")[0] == 400
    assert gui.get("/api/run/file?id=20261201-101500-x&path=../../questions/enum.json")[0] == 404


# -- status, runs ---------------------------------------------------------------

def test_status_from_check(gui):
    status, data = gui.get("/api/status")
    assert status == 200 and data["version"] == "0.1.0" and data["errors"] == 0


def test_status_unknown_tag_is_an_error(gui):
    status, data = gui.get("/api/status?tag=nope")
    assert status == 422 and "nope" in data["error"]


def test_runs_and_run_detail(gui):
    status, (run,) = gui.get("/api/runs")
    assert status == 200 and run["tag"] == "x" and run["corpus_id"] == "0.1.0+test.x"
    status, data = gui.get("/api/run?id=20261201-101500-x")
    assert data["kind"] == "lint"
    (row,) = data["rows"]
    assert row["score"] == 0.4 and row["error"] == "#1: boom" and row["candidate"] == "Sm.A"
    status, doc = gui.get(f"/api/run/file?id=20261201-101500-x&path={row['path']}")
    assert status == 200 and doc["candidate_id"] == "Sm.A"


def test_unknown_endpoint(gui):
    assert gui.get("/api/nope")[0] == 404


# -- questions and views --------------------------------------------------------

def test_variant_edit_check_delete(gui, root):
    status, res = gui.call("POST", "/api/variant", {"path": "questions/enum.json", "tag": "x"})
    assert status == 200 and res["path"] == "questions/test-x-enum.json"
    assert gui.call("POST", "/api/variant", {"path": "questions/enum.json", "tag": "x"})[0] == 409

    _, corpus = gui.get("/api/corpus?tag=x")
    enum = next(f for f in corpus["loaded"] if f["id"] == "enum.collection-of-alternatives")
    assert enum["file"] == "questions/test-x-enum.json" and enum["variant_of"] == "enum.json"

    _, f = gui.get("/api/file?path=questions/test-x-enum.json")
    assert f["released"] is False
    doc = json.loads(f["text"])
    doc["questions"][0]["question"]["childrenarealternatives"]["instructions"] = "Reworded?"
    status, res = gui.call("PUT", "/api/file", {"path": f["path"], "text": json.dumps(doc)})
    assert status == 200 and res["check"]["errors"] == 0 and res["check"]["tag"] == "x"
    assert "Reworded?" in (root / "questions" / "test-x-enum.json").read_text()

    doc["id"] = "other"
    _, res = gui.call("PUT", "/api/file", {"path": f["path"], "text": json.dumps(doc)})
    assert any("must keep the id" in x["message"] for x in res["check"]["findings"])

    doc["version"] = "9.9.9"
    status, res = gui.call("PUT", "/api/file", {"path": f["path"], "text": json.dumps(doc)})
    assert status == 400 and "version" in res["error"]
    assert gui.call("PUT", "/api/file", {"path": f["path"], "text": "{nope"})[0] == 400

    assert gui.call("DELETE", "/api/file?path=questions/test-x-enum.json")[0] == 200
    assert not (root / "questions" / "test-x-enum.json").exists()


def test_released_files_are_protected(gui, root):
    before = (root / "questions" / "enum.json").read_text()
    status, _ = gui.call("PUT", "/api/file", {"path": "questions/enum.json", "text": before})
    assert status == 409
    assert gui.call("DELETE", "/api/file?path=questions/enum.json")[0] == 403
    status, _ = gui.call("PUT", "/api/file", {"path": "questions/enum.json", "text": before,
                                              "allow_release": True})
    assert status == 200


def test_new_from_template(gui, root):
    status, res = gui.call("POST", "/api/new", {"kind": "view", "name": "my-view", "tag": "x"})
    assert status == 200 and res["path"] == "views/test-x-my-view.json"
    doc = json.loads((root / res["path"]).read_text())
    assert doc["id"] == "my-view" and doc["version"] == "0.1.0"
    assert gui.call("POST", "/api/new", {"kind": "view", "name": "id-description",
                                         "tag": "x"})[0] == 409
    assert gui.call("POST", "/api/new", {"kind": "view", "name": "../x"})[0] == 400


# -- models -----------------------------------------------------------------------

def test_files_elements_candidates(gui):
    _, res = gui.get("/api/files")
    assert "model.json" in res["files"]
    assert not any(f.startswith(("questions/", "benchmarks/")) for f in res["files"])
    _, res = gui.get("/api/elements?file=model.json")
    assert "Sm.A" in {e["path"] for e in res["elements"]}
    _, res = gui.get("/api/elements?file=model.json&element=Sm.A&view=id-description")
    assert res["state"]["element"]["path"] == "Sm.A"
    _, res = gui.get("/api/candidates?file=model.json")
    assert "enum.collection-of-alternatives" in {
        q["question_set_id"] for q in res["candidates"]["Sm.A"]}


# -- settings, decider, jobs -----------------------------------------------------

def test_settings_refuse_secrets(gui, root):
    status, res = gui.call("PUT", "/api/settings", {"decider": {"url": "http://x:1", "timeout": 5}})
    assert status == 200 and res["decider"]["url"] == "http://x:1"
    assert gui.call("PUT", "/api/settings", {"decider": {"api_key": "s3cret"}})[0] == 400
    assert "s3cret" not in (root / ".aaslint-gui.json").read_text()


def _wait(gui, timeout=120):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        _, res = gui.get("/api/jobs/current")
        if res["job"]["state"] != "running":
            return res["job"]
        time.sleep(0.2)
    raise AssertionError("job did not finish")


def test_lint_job_with_decider_and_compare(gui, root):
    decider = _serve(ThreadingHTTPServer(("127.0.0.1", 0), FakeDecider))
    url = f"http://127.0.0.1:{decider.server_address[1]}"
    try:
        gui.call("PUT", "/api/settings", {"decider": {"url": url, "timeout": 10}})
        _, res = gui.call("POST", "/api/decider-check")
        assert res["ok"] and res["answer"]["value"] == 0.7

        body = {"kind": "lint", "file": "model.json", "with_decider": True,
                "question_sets": ["enum.collection-of-alternatives"]}
        status, _ = gui.call("POST", "/api/jobs", body)
        assert status == 200
        job = _wait(gui)
        assert job["state"] == "done", job["log"]
        assert job["progress"] == [10, 10] and job["run_id"]
        _, run = gui.get(f"/api/run?id={job['run_id']}")
        assert {r["candidate"] for r in run["rows"]} == {"Sm.A", "Sm.B"}
        assert all(isinstance(r["score"], float) for r in run["rows"])

        _, res = gui.call("POST", "/api/rescore", {
            "id": job["run_id"], "question_set": "enum.collection-of-alternatives",
            "activation": "(#1 + #2 + #3.singular + #4.singular + #5.enum_property) / 5"})
        assert len(res["results"]) == 2

        time.sleep(1.1)  # run folders are named by the second
        gui.call("POST", "/api/variant", {"path": "questions/enum.json", "tag": "x"})
        status, _ = gui.call("POST", "/api/jobs", {**body, "tag": "x"})
        job2 = _wait(gui)
        assert job2["state"] == "done" and job2["run_id"].endswith("-x")
        status, res = gui.get(f"/api/compare?a={job['run_id']}&b={job2['run_id']}")
        assert status == 200 and res["kind"] == "lint" and len(res["scores"]) == 2
    finally:
        decider.shutdown()
        decider.server_close()


def test_job_rules(gui):
    assert gui.call("POST", "/api/jobs", {"kind": "rm"})[0] == 400
    assert gui.call("POST", "/api/jobs", {"kind": "lint", "file": "../x.json"})[0] == 403
    assert gui.call("POST", "/api/jobs", {"kind": "bench",
                                          "benchmark": "questions/enum.json"})[0] == 403
    assert gui.call("POST", "/api/jobs", {"kind": "lint", "file": "model.json",
                                          "candidates": "Sm.A"})[0] == 400


def test_dry_run_job_and_cancel(gui):
    status, _ = gui.call("POST", "/api/jobs", {"kind": "lint", "file": "model.json"})
    assert status == 200
    job = _wait(gui)
    assert job["state"] == "done" and job["run_id"]
    _, res = gui.call("DELETE", "/api/jobs/current")
    assert res["job"]["state"] == "done"  # nothing left to cancel


def test_compare_test_set_guard_passes_through(gui, root):
    for name in ("bench-20261201-100000", "bench-20261201-100001"):
        d = root / "runs" / name
        d.mkdir()
        (d / "report.json").write_text(json.dumps({
            "benchmark_file": "benchmarks/aas-smt-semantic-quality.json",
            "benchmark_role": "test", "checks": {}}), encoding="utf-8")
    status, res = gui.get("/api/compare?a=bench-20261201-100000&b=bench-20261201-100001")
    assert status == 422 and "--allow-test-set" in res["error"]
    status, res = gui.get("/api/compare?a=bench-20261201-100000&b=bench-20261201-100001"
                          "&allow_test_set=1")
    assert status == 200 and any("TEST SET" in n for n in res["notes"])
