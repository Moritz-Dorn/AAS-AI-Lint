import json
import shutil
from pathlib import Path

import pytest

from aaslint.cli import main
from aaslint.versioning import set_version

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for d in ("questions", "views", "schemas"):
        shutil.copytree(ROOT / d, tmp_path / d, ignore=shutil.ignore_patterns("test-*"))
    (tmp_path / "model.json").write_text(json.dumps({"submodels": [{
        "modelType": "Submodel", "id": "urn:sm", "idShort": "Sm",
        "submodelElements": [{"modelType": "SubmodelElementCollection", "idShort": "A",
                              "value": []}]}]}), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _version(path: Path):
    return json.loads(path.read_text(encoding="utf-8")).get("version")


def test_shipped_files_share_one_version():
    files = list((ROOT / "questions").glob("*.json")) + list((ROOT / "views").glob("*.json"))
    assert {_version(f) for f in files} == {_version(ROOT / "questions" / "enum.json")}
    assert _version(ROOT / "questions" / "enum.json") is not None


def test_set_version_changes_only_the_header(repo, capsys):
    before = (repo / "views" / "element-view.json").read_text(encoding="utf-8")
    assert main(["set-version", "0.2.0"]) == 0
    after = (repo / "views" / "element-view.json").read_text(encoding="utf-8")

    diff = [(a, b) for a, b in zip(before.splitlines(), after.splitlines()) if a != b]
    assert len(diff) == 1 and '"version": "0.2.0"' in diff[0][1]
    # the view's own "version" selector inside the pattern is untouched
    assert json.loads(after)["pattern"]["smt"]["version"] == "$submodel.administration.version"
    assert all(_version(f) == "0.2.0" for f in (repo / "questions").glob("*.json"))
    assert main(["check", "--json"]) == 0


def test_set_version_inserts_missing_header(tmp_path):
    f = tmp_path / "v.json"
    f.write_text('{\n  "$schema": "x",\n  "id": "v"\n}\n', encoding="utf-8")
    set_version([f], "1.0.0")
    assert f.read_text(encoding="utf-8").splitlines()[2] == '  "version": "1.0.0",'
    with pytest.raises(ValueError, match="1.2.3"):
        set_version([f], "v1")


def test_check_reports_mixed_versions(repo, capsys):
    path = repo / "views" / "id-description.json"
    path.write_text(path.read_text(encoding="utf-8").replace('"0.1.0"', '"9.9.9"', 1),
                    encoding="utf-8")
    assert main(["check", "--json"]) == 1
    findings = json.loads(capsys.readouterr().out)["findings"]
    assert any("must share one version" in f["message"] and "9.9.9: id-description.json"
               in f["message"] for f in findings)


def test_versions_are_written_to_run_logs(repo, capsys):
    assert main(["model.json", "--question-set", "enum.collection-of-alternatives",
                 "--run", "--runs-dir", "runs"]) == 0
    capsys.readouterr()
    (run_dir,) = (repo / "runs").iterdir()
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["corpus_version"] == "0.1.0"
    assert summary["corpus"]["problem"] is None
    qrun = json.loads((run_dir / "questions" / "enum.collection-of-alternatives"
                       / "Sm.A.json").read_text(encoding="utf-8"))
    assert qrun["question_set_version"] == "0.1.0"
    assert {s["view_version"] for s in qrun["subquestions"]} == {"0.1.0"}

    assert main(["model.json"]) == 0
    assert json.loads(capsys.readouterr().out)["corpus_version"] == "0.1.0"
