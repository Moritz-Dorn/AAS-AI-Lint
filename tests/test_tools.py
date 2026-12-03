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
        shutil.copytree(ROOT / d, tmp_path / d, ignore=shutil.ignore_patterns("test-*"))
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


def test_view_json(repo, capsys, monkeypatch):
    monkeypatch.chdir(repo)
    assert main(["view", "model.json", "--json"]) == 0
    elements = json.loads(capsys.readouterr().out)["elements"]
    assert {"path": "Sm.A", "model_type": "SubmodelElementCollection",
            "id_short": "A", "semantic_id": None} in elements

    assert main(["view", "model.json", "Sm.A", "--json"]) == 0
    res = json.loads(capsys.readouterr().out)
    assert res["element"]["path"] == "Sm.A"
    assert "id-description" in {v["id"] for v in res["views"]}

    assert main(["view", "model.json", "Sm.A", "id-description", "--json"]) == 0
    res = json.loads(capsys.readouterr().out)
    assert res["view"] == "id-description" and res["source"] == "id-description.json"
    assert res["state"]["element"]["path"] == "Sm.A"


def test_lint_filters_question_set_and_candidate(repo, capsys, monkeypatch):
    monkeypatch.chdir(repo)
    assert main(["model.json", "--candidate", "*.B"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [q["candidate_id"] for q in out["question_runs"]] == ["Sm.B"]

    assert main(["model.json", "--question-set", "nope"]) == 2
    assert "unknown question set" in capsys.readouterr().err


CD_MODEL = {
    "submodels": [
        {"modelType": "Submodel", "id": f"urn:sm_{i}", "submodelElements": [{
            "modelType": "Property", "idShort": "same", "valueType": "xs:double",
            "semanticId": {"type": "ExternalReference",
                           "keys": [{"type": "GlobalReference", "value": f"urn:cd_{i}"}]},
        }]}
        for i in range(2)
    ],
    "conceptDescriptions": [
        {"modelType": "ConceptDescription", "id": "urn:cd_0",
         "embeddedDataSpecifications": [{
             "dataSpecification": {"type": "ExternalReference",
                                   "keys": [{"type": "GlobalReference", "value": "urn:ds"}]},
             "dataSpecificationContent": {
                 "modelType": "DataSpecificationIec61360",
                 "preferredName": [{"language": "en", "text": "energy"}],
                 "definition": [{"language": "de", "text": "Energie"},
                                {"language": "en", "text": "Energy consumption"}],
                 "unit": "Wh"}}]},
        {"modelType": "ConceptDescription", "id": "urn:cd_1",
         "description": [{"language": "en", "text": "A date"}]},
    ],
}


def test_submodels_without_id_short_get_unique_paths(tmp_path):
    from aaslint import AasModel

    path = tmp_path / "m.json"
    path.write_text(json.dumps(CD_MODEL), encoding="utf-8")
    model = AasModel.load(path)
    nodes = [sm.children[0] for sm in model.submodels]
    assert [n.path for n in nodes] == ["urn:sm_0.same", "urn:sm_1.same"]
    assert model.resolve("urn:sm_1.same") is nodes[1]


def test_concept_description_field(tmp_path):
    from aaslint import AasModel
    from aaslint.views import _select

    path = tmp_path / "m.json"
    path.write_text(json.dumps(CD_MODEL), encoding="utf-8")
    model = AasModel.load(path)
    a, b = (sm.children[0] for sm in model.submodels)
    assert _select("$.conceptDescription.definition", a) == "Energy consumption"
    assert _select("$.conceptDescription.unit", a) == "Wh"
    assert _select("$.conceptDescription.preferredName", a) == "energy"
    assert _select("$.conceptDescription.description", b) == "A date"
    assert _select("$.conceptDescription.unit", b) is None


def test_requires_filters_candidates(tmp_path, capsys, monkeypatch):
    for d in ("questions", "views", "schemas"):
        shutil.copytree(ROOT / d, tmp_path / d, ignore=shutil.ignore_patterns("test-*"))
    (tmp_path / "m.json").write_text(json.dumps(CD_MODEL), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["m.json", "--question-set", "semantic.concept-description-to-unit"]) == 0
    out = json.loads(capsys.readouterr().out)
    # only urn:sm_0 has a unit in its concept description
    assert [q["candidate_id"] for q in out["question_runs"]] == ["urn:sm_0.same"]
    assert out["warnings"] == []


def test_check_reports_bad_requires(repo, capsys):
    _edit(repo / "questions" / "cd-unit.json", lambda d: d.update(Requires=["$.a b"]))
    rc, out = _check(repo, capsys)
    assert rc == 1
    assert any("Requires[0]: bad selector" in f["message"] for f in out["findings"])


DATASET = ROOT / "data" / "aas-smt-semantic-quality" / "experiment_data"


@pytest.mark.skipif(not DATASET.exists(), reason="dataset not present")
@pytest.mark.parametrize("check, question_set", [
    ("concept_description_to_value_type", "semantic.concept-description-to-value-type"),
    ("concept_description_to_unit", "semantic.concept-description-to-unit"),
    ("concept_description_to_description", "semantic.concept-description-to-description"),
    ("description_to_id_short", "semantic.description-to-id-short"),
    ("description_to_display_name", "semantic.description-to-display-name"),
])
def test_each_dataset_case_yields_one_candidate(check, question_set, capsys, monkeypatch):
    monkeypatch.chdir(ROOT)
    cases = [p for p in DATASET.glob(f"{check}/*/*/model.json")
             if p.parent.name != "all_joined_together"]
    assert cases
    for case in cases:
        assert main([str(case), "--question-set", question_set]) == 0
        out = json.loads(capsys.readouterr().out)
        assert len(out["question_runs"]) == 1, case
        assert out["warnings"] == [], case
