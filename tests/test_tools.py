import json
import shutil
from pathlib import Path

import pytest

from aaslint.cli import main
from aaslint.views import pattern_problems

ROOT = Path(__file__).resolve().parents[1]

MODEL = {
    "submodels": [{
        "modelType": "Submodel", "id": "https://example.com/sm", "idShort": "Sm",
        "submodelElements": [
            {"modelType": "SubmodelElementCollection", "idShort": "A",
             "value": [{"modelType": "Property", "idShort": "P", "valueType": "xs:string"}]},
            {"modelType": "SubmodelElementCollection", "idShort": "B", "value": []},
        ],
    }]
}


@pytest.fixture
def repo(tmp_path):
    """Copy of the real questions/, views/ and schemas/ plus a tiny model."""
    for d in ("questions", "views", "schemas"):
        shutil.copytree(ROOT / d, tmp_path / d)
    (tmp_path / "model.json").write_text(json.dumps(MODEL), encoding="utf-8")
    return tmp_path


def _check(repo, capsys, *extra):
    rc = main(["check", "--questions-dir", str(repo / "questions"),
               "--views-dir", str(repo / "views"), "--schemas-dir", str(repo / "schemas"),
               "--json", *extra])
    return rc, json.loads(capsys.readouterr().out)


def _edit(path: Path, change):
    doc = json.loads(path.read_text(encoding="utf-8"))
    change(doc)
    path.write_text(json.dumps(doc), encoding="utf-8")


def test_check_passes_on_shipped_questions_and_views(repo, capsys):
    rc, out = _check(repo, capsys)
    assert rc == 0, out["findings"]
    assert out["errors"] == 0


def test_check_reports_problems_with_file_and_location(repo, capsys):
    q = repo / "questions" / "enum.json"

    def break_it(doc):
        doc["questions"][0]["view"] = "does-not-exist"
        doc["questions"][2]["question"]["plurality"]["type"] = "choise"
        doc["Activation"] = "#1"

    _edit(q, break_it)
    (repo / "questions" / "broken.json").write_text("{ nope", encoding="utf-8")
    _edit(repo / "views" / "id-description.json",
          lambda d: d["pattern"]["element"].update(x="$.bad selector"))

    rc, out = _check(repo, capsys)
    assert rc == 1
    messages = [f"{Path(f['file']).name}: {f['message']}" for f in out["findings"]]
    text = "\n".join(messages)
    assert "enum.json: subquestion #1: unknown view 'does-not-exist'" in text
    assert "type 'choise' must be one of: choice, noul, score" in text
    assert "broken.json: invalid JSON" in text
    assert "id-description.json: pattern.element.x: bad selector" in text


def test_check_activation_must_reference_all_subquestions(repo, capsys):
    _edit(repo / "questions" / "enum.json", lambda d: d.update(Activation="#1 + #2"))
    rc, out = _check(repo, capsys)
    assert rc == 1
    assert any("missing: #3, #4, #5" in f["message"] for f in out["findings"])


def test_check_view_must_fit_candidate(repo, capsys):
    _edit(repo / "questions" / "enum.json", lambda d: d.update(Candidate="Property"))
    rc, out = _check(repo, capsys)
    assert any("not to Candidate 'Property'" in f["message"] for f in out["findings"])
    _edit(repo / "questions" / "enum.json", lambda d: d.update(Candidate="SubmodelElement"))
    rc, out = _check(repo, capsys)
    assert rc == 0
    assert any("other SubmodelElement candidates will be skipped" in f["message"]
               for f in out["findings"])


def test_check_view_file_name_and_duplicates(repo, capsys):
    shutil.copy(repo / "views" / "id-description.json", repo / "views" / "copy.json")
    rc, out = _check(repo, capsys)
    assert rc == 1
    assert any("duplicate view id 'id-description'" in f["message"] for f in out["findings"])


def test_pattern_problems():
    assert pattern_problems({"a": "$.children[*].idShort", "b": "$submodel.idShort",
                             "c": "text", "d": "$$literal"}) == []
    assert pattern_problems({"a": {"$each": "$.children"}}) == ["pattern.a: '$each' needs a 'map'"]


def test_view_lists_elements_views_and_renders(repo, capsys, monkeypatch):
    monkeypatch.chdir(repo)
    assert main(["view", "model.json"]) == 0
    out = capsys.readouterr().out
    assert "SubmodelElementCollection    Sm.A" in out and "Property" in out

    assert main(["view", "model.json", "Sm.A"]) == 0
    assert "id-description" in capsys.readouterr().out

    assert main(["view", "model.json", "Sm.A", "id-description"]) == 0
    state = json.loads(capsys.readouterr().out)
    assert state["element"]["path"] == "Sm.A"

    assert main(["view", "model.json", "Sm.Nope", "id-description"]) == 2
    assert main(["view", "model.json", "Sm.A", "nope"]) == 2


def test_lint_filters_question_set_and_candidate(repo, capsys, monkeypatch):
    monkeypatch.chdir(repo)
    assert main(["model.json", "--candidate", "*.B"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [q["candidate_id"] for q in out["question_runs"]] == ["Sm.B"]

    assert main(["model.json", "--question-set", "nope"]) == 2
    assert "unknown question set" in capsys.readouterr().err
