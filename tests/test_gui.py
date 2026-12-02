import json
import shutil
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from aaslint.gui.server import make_server

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def gui(tmp_path):
    for d in ("questions", "views", "schemas"):
        shutil.copytree(ROOT / d, tmp_path / d)
    run = tmp_path / "runs" / "20261201-101500-x"
    run.mkdir(parents=True)
    (run / "summary.json").write_text(json.dumps({"run": {
        "id": run.name, "kind": "lint", "tag": "x", "corpus_id": "0.1.0+test.x",
        "created": "2026-12-01T10:15:00"}}), encoding="utf-8")
    server = make_server(tmp_path, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _get(url):
    try:
        with urllib.request.urlopen(url, timeout=60) as res:
            return res.status, res.headers.get("Content-Type"), res.read()
    except urllib.error.HTTPError as ex:
        return ex.code, ex.headers.get("Content-Type"), ex.read()


def test_page_and_static_files(gui):
    status, ctype, body = _get(gui + "/")
    assert status == 200 and ctype.startswith("text/html") and b"aaslint" in body
    status, ctype, _ = _get(gui + "/static/app.js")
    assert status == 200 and "javascript" in ctype


def test_static_cannot_leave_its_folder(gui):
    for path in ("/static/../server.py", "/static/%2e%2e/server.py", "/static/../../cli.py"):
        assert _get(gui + path)[0] == 404


def test_status_from_check(gui):
    status, _, body = _get(gui + "/api/status")
    data = json.loads(body)
    assert status == 200 and data["version"] == "0.1.0" and data["errors"] == 0


def test_status_unknown_tag_is_an_error(gui):
    status, _, body = _get(gui + "/api/status?tag=nope")
    assert status == 502 and "nope" in json.loads(body)["error"]


def test_runs_from_cli(gui):
    status, _, body = _get(gui + "/api/runs")
    (run,) = json.loads(body)
    assert status == 200 and run["tag"] == "x" and run["corpus_id"] == "0.1.0+test.x"


def test_unknown_endpoint(gui):
    assert _get(gui + "/api/nope")[0] == 404
