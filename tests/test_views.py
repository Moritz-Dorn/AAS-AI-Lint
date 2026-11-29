import json
from pathlib import Path

import pytest

from aaslint import AasModel, ElementNotFound, ViewError, build_view, load_view

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = (ROOT / "submodel-templates/published/Sizing of Power Drive Trains"
            / "1/0/IDTA 02021-1-0_Template_Sizing of Power Drive Trains.json")
VIEW = ROOT / "views/element-view.json"


def q(card):
    return [{"type": "Cardinality", "value": card}]


@pytest.fixture
def model():
    return AasModel({"submodels": [{
        "modelType": "Submodel", "idShort": "Sm", "id": "https://ex.com/sm/1.0",
        "administration": {"version": "1"},
        "submodelElements": [
            {"modelType": "SubmodelElementCollection", "idShort": "Coll",
             "description": [{"language": "de", "text": "Hallo"},
                             {"language": "en", "text": "Hello"}],
             "qualifiers": q("One"),
             "value": [
                 {"modelType": "Property", "idShort": "A", "qualifiers": q("ZeroToOne")},
                 {"modelType": "SubmodelElementList", "idShort": "L", "value": [
                     {"modelType": "Property", "value": "x"}]},
             ]},
        ]}]})


def view(pattern, types=("SubmodelElement",)):
    from aaslint.views import View
    return View("v", "v", tuple(types), "json", pattern)


def test_resolve_paths(model):
    assert model.resolve("Sm.Coll.A").raw["idShort"] == "A"
    assert model.resolve("https://ex.com/sm/1.0.Coll").path == "Sm.Coll"
    assert model.resolve("Sm.Coll.L[0]").path == "Sm.Coll.L[0]"
    assert model.resolve("Sm").model_type == "Submodel"


@pytest.mark.parametrize("bad", ["Nope.Coll", "Sm.Missing", "Sm.Coll.L[5]",
                                 "Sm.Coll.A[0]", "Sm.Coll..A"])
def test_resolve_errors(model, bad):
    with pytest.raises(ElementNotFound):
        model.resolve(bad)


def test_build_view_fields(model):
    out = build_view(model, "Sm.Coll", view({
        "path": "$.path", "sm": "$submodel.administration.version",
        "desc": "$.description", "card": "$.cardinality",
        "names": "$.children[*].idShort", "lit": "text", "dollar": "$$x",
        "kids": {"$each": "$.children", "map": {"n": "$.idShort", "t": "$.modelType"}},
        "missing": "$.nonexistent",
    }))
    assert out == {
        "path": "Sm.Coll", "sm": "1", "desc": "Hello", "card": "One",
        "names": ["A", "L"], "lit": "text", "dollar": "$x",
        "kids": [{"n": "A", "t": "Property"}, {"n": "L", "t": "SubmodelElementList"}],
        "missing": None,
    }


def test_elementtype_mismatch(model):
    with pytest.raises(ViewError):
        build_view(model, "Sm.Coll", view({}, ("Property",)))
    assert build_view(model, "Sm.Coll.A", view({}, ("DataElement",))) == {}


def test_bad_selector(model):
    with pytest.raises(ViewError):
        build_view(model, "Sm.Coll", view({"x": "$.idShort[*]"}))


def test_load_view_validation(tmp_path):
    p = tmp_path / "v.json"
    p.write_text(json.dumps({"id": "x"}))
    with pytest.raises(ViewError):
        load_view(p)


def test_load_is_tolerant_and_collects_verification_messages(tmp_path):
    p = tmp_path / "bad_verify.json"
    p.write_text(json.dumps({
        "submodels": [{"modelType": "Submodel", "id": "x", "idShort": "1bad"}],
    }))
    m = AasModel.load(p)
    assert m.submodels[0].raw["idShort"] == "1bad"
    assert m.validation_messages
    assert any(msg.code in {"verification-error", "dependency-missing"}
               for msg in m.validation_messages)


def test_load_is_tolerant_on_parse_failure(tmp_path):
    p = tmp_path / "bad_parse.json"
    p.write_text(json.dumps({
        "submodels": [{
            "modelType": "Submodel",
            "id": "x",
            "idShort": "Sm",
            "submodelElements": [{"modelType": "Property", "idShort": "A"}],
        }],
    }))
    m = AasModel.load(p)
    assert m.resolve("Sm.A").raw["idShort"] == "A"
    assert m.validation_messages
    assert m.validation_messages[0].code in {"parse-failed", "dependency-missing"}


@pytest.mark.skipif(not TEMPLATE.exists(), reason="templates not checked out")
def test_real_template_with_repo_view():
    m = AasModel.load(TEMPLATE)
    sm = m.submodels[0].raw["idShort"]
    state = build_view(m, f"{sm}.TransformationMechanism", VIEW)
    assert state["collection"]["idShort"] == "TransformationMechanism"
    assert state["collection"]["cardinality"] == "ZeroToOne"
    assert "Fan" in [c["idShort"] for c in state["children"]]
