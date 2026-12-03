import json
import shutil
from pathlib import Path

import pytest

from aaslint.cli import main
from aaslint.corpus import TagError, corpus_files, known_tags, validate_tag

ROOT = Path(__file__).resolve().parents[1]
MODEL = {"submodels": [{
    "modelType": "Submodel", "id": "urn:sm", "idShort": "Sm",
    "submodelElements": [{"modelType": "SubmodelElementCollection", "idShort": "A",
                          "value": []}]}]}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for d in ("questions", "views", "schemas"):
        shutil.copytree(ROOT / d, tmp_path / d, ignore=shutil.ignore_patterns("test-*"))
    (tmp_path / "model.json").write_text(json.dumps(MODEL), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _variant(repo, directory, name, tag, change):
    src = repo / directory / name
    doc = json.loads(src.read_text(encoding="utf-8"))
    change(doc)
    dst = repo / directory / f"test-{tag}-{name}"
    dst.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return dst


def _reword(doc):
    doc["questions"][0]["question"]["childrenarealternatives"]["instructions"] = "Reworded?"


def test_corpus_files_resolution(repo):
    _variant(repo, "questions", "enum.json", "x", _reword)
    (repo / "questions" / "test-x-new.json").write_text("{}", encoding="utf-8")
    (repo / "questions" / "test-y-enum.json").write_text("{}", encoding="utf-8")

    released = [f.path.name for f in corpus_files(repo / "questions")]
    assert "enum.json" in released and not any(n.startswith("test-") for n in released)

    tagged = {f.name: f for f in corpus_files(repo / "questions", "x")}
    assert tagged["enum.json"].path.name == "test-x-enum.json"
    assert tagged["enum.json"].replaces.name == "enum.json"
    assert tagged["new.json"].replaces is None and tagged["new.json"].tag == "x"
    assert tagged["cd-unit.json"].path.name == "cd-unit.json"
    assert not any("test-y-" in f.path.name for f in tagged.values())
    assert known_tags(repo / "questions") == {"x": 2, "y": 1}


def test_validate_tag(repo):
    _variant(repo, "questions", "enum.json", "x", _reword)
    validate_tag("x", repo / "questions", repo / "views")
    with pytest.raises(TagError, match="known tags: x"):
        validate_tag("nope", repo / "questions", repo / "views")
    with pytest.raises(TagError, match="letters, digits"):
        validate_tag("a-b", repo / "questions")


def test_check_without_and_with_tag(repo, capsys):
    _variant(repo, "questions", "enum.json", "x", _reword)
    assert main(["check", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert any(f["level"] == "info" and "x (1 file)" in f["message"] for f in out["findings"])

    assert main(["check", "--json", "--tag", "x"]) == 0
    assert json.loads(capsys.readouterr().out)["errors"] == 0


def test_check_variant_rules(repo, capsys):
    _variant(repo, "questions", "enum.json", "x", lambda d: d.update(id="other"))
    _variant(repo, "views", "id-description.json", "x", lambda d: None)
    (repo / "questions" / "test-broken.json").write_text("{}", encoding="utf-8")
    assert main(["check", "--json", "--tag", "x"]) == 1
    messages = [f["message"] for f in json.loads(capsys.readouterr().out)["findings"]]
    assert any("must keep the id of enum.json" in m for m in messages)
    assert any("must be named test-<tag>-<file name>.json" in m for m in messages)
    # the view variant keeps its id and its name rule ignores the prefix
    assert not any("file name should match" in m for m in messages)


def test_lint_with_tag_records_variant(repo, capsys):
    _variant(repo, "questions", "enum.json", "x", _reword)
    _variant(repo, "views", "id-description.json", "x", lambda d: None)

    assert main(["model.json", "--question-set", "enum.collection-of-alternatives"]) == 0
    released = json.loads(capsys.readouterr().out)
    assert released["tag"] is None and released["variants"] == []

    assert main(["model.json", "--tag", "x", "--run", "--runs-dir", "runs"]) == 0
    capsys.readouterr()
    (run_dir,) = (repo / "runs").iterdir()
    assert run_dir.name.endswith("-x")
    run = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))["run"]
    assert run["tag"] == "x"
    assert run["corpus_id"].startswith("0.1.0+test.x")
    assert run["files"]["questions"]["enum.collection-of-alternatives"] == "test-x-enum.json"
    assert run["files"]["views"]["id-description"] == "test-x-id-description.json"
    assert run["variants"] == ["questions/test-x-enum.json", "views/test-x-id-description.json"]
    qrun = json.loads((run_dir / "questions" / "enum.collection-of-alternatives"
                       / "Sm.A.json").read_text(encoding="utf-8"))
    assert qrun["tag"] == "x"
    assert qrun["subquestions"][0]["question"]["instructions"] == "Reworded?"


def test_unknown_tag_is_an_error(repo, capsys):
    assert main(["model.json", "--tag", "nope"]) == 2
    assert "no test-nope-*.json files found" in capsys.readouterr().err


def test_set_version_ignores_variants(repo, capsys):
    variant = _variant(repo, "questions", "enum.json", "x", _reword)
    before = variant.read_text(encoding="utf-8")
    assert main(["set-version", "0.2.0"]) == 0
    assert variant.read_text(encoding="utf-8") == before
