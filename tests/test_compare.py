import json
import shutil
from pathlib import Path

import pytest

from aaslint.cli import main
from aaslint.decider import Answer, register_backend

ROOT = Path(__file__).resolve().parents[1]
MODEL = {"submodels": [{
    "modelType": "Submodel", "id": "urn:sm", "idShort": "Sm",
    "submodelElements": [
        {"modelType": "SubmodelElementCollection", "idShort": name,
         "value": [{"modelType": "Property", "idShort": "P", "valueType": "xs:string"}]}
        for name in ("A", "B")]}]}


class _Wording:
    """Answers yes (0.9) when the instructions contain 'Reworded', else 0.6."""

    def __init__(self, **kwargs):
        pass

    def ask(self, state, name, question):
        if question["type"] == "noul":
            return Answer("noul", 0.9 if "Reworded" in str(question["instructions"]) else 0.6)
        labels = list(question["criteria"])
        return Answer("choice", labels[0], None, {l: 1 / len(labels) for l in labels})

    def close(self):
        pass


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for d in ("questions", "views", "schemas"):
        shutil.copytree(ROOT / d, tmp_path / d, ignore=shutil.ignore_patterns("test-*"))
    (tmp_path / "model.json").write_text(json.dumps(MODEL), encoding="utf-8")
    doc = json.loads((tmp_path / "questions" / "enum.json").read_text(encoding="utf-8"))
    doc["questions"][0]["question"]["childrenarealternatives"]["instructions"] = "Reworded?"
    (tmp_path / "questions" / "test-x-enum.json").write_text(json.dumps(doc), encoding="utf-8")
    register_backend("wording", _Wording)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _lint(*extra):
    args = ["model.json", "--question-set", "enum.collection-of-alternatives",
            "--decider-backend", "wording", "--decider-url", "x", "--run",
            "--runs-dir", "runs", *extra]
    assert main(args) == 0


def test_runs_lists_tag_and_corpus_id(repo, capsys):
    _lint()
    _lint("--tag", "x")
    capsys.readouterr()
    assert main(["runs", "--json"]) == 0
    runs = json.loads(capsys.readouterr().out)
    assert sorted(r.get("tag") or "-" for r in runs) == ["-", "x"]
    assert {r["kind"] for r in runs} == {"lint"}
    assert main(["runs", "--tag", "x"]) == 0
    table = capsys.readouterr().out
    assert "0.1.0+test.x" in table


def test_compare_lint_runs_shows_change_and_deltas(repo, capsys):
    _lint()
    _lint("--tag", "x")
    capsys.readouterr()
    release = next(p for p in (repo / "runs").iterdir() if not p.name.endswith("-x"))
    variant = next(p for p in (repo / "runs").iterdir() if p.name.endswith("-x"))

    assert main(["compare", str(release), str(variant), "--json"]) == 0
    res = json.loads(capsys.readouterr().out)
    (change,) = res["changes"]["enum.collection-of-alternatives"]
    assert change.startswith("#1 instructions:") and "Reworded?" in change
    deltas = {r["candidate"]: r["delta"] for r in res["scores"]}
    # #1 certainty: 0.6 -> 0.2, 0.9 -> 0.8; weight 1 of 8
    assert deltas == {"Sm.A": pytest.approx(0.6 / 8), "Sm.B": pytest.approx(0.6 / 8)}

    assert main(["compare", str(release), str(variant)]) == 0
    text = capsys.readouterr().out
    assert "what changed" in text and "B: Reworded?" in text and "+0.08" in text


def test_compare_rejects_mixed_kinds_and_non_runs(repo, capsys):
    _lint()
    (run,) = (repo / "runs").iterdir()
    assert main(["compare", str(run), str(repo)]) == 2
    assert "not a run folder" in capsys.readouterr().err


def _bench_run(repo, role):
    data = repo / "data" / "check" / "unexpected" / "c1"
    data.mkdir(parents=True, exist_ok=True)
    (data / "model.json").write_text(json.dumps(MODEL), encoding="utf-8")
    (repo / "bench.json").write_text(json.dumps({
        "role": role, "root": "data",
        "checks": {"check": {"question_set": "enum.collection-of-alternatives"}}}),
        encoding="utf-8")
    assert main(["bench", "bench.json", "--decider-backend", "wording",
                 "--decider-url", "x", "--runs-dir", "bruns", "--json"]) == 0


def test_compare_refuses_test_set_unless_allowed(repo, capsys):
    import time

    _bench_run(repo, "test")
    time.sleep(1.1)
    _bench_run(repo, "test")
    capsys.readouterr()
    a, b = sorted((repo / "bruns").iterdir())
    assert main(["compare", str(a), str(b)]) == 2
    assert "tuning on the test set" in capsys.readouterr().err
    assert main(["compare", str(a), str(b), "--allow-test-set", "--json"]) == 0
    res = json.loads(capsys.readouterr().out)
    assert any("TEST SET" in n for n in res["notes"])
    assert set(res["metrics"]) == {"check"}


def test_compare_dev_bench_runs(repo, capsys):
    import time

    _bench_run(repo, "dev")
    time.sleep(1.1)
    _bench_run(repo, "dev")
    capsys.readouterr()
    a, b = sorted((repo / "bruns").iterdir())
    assert main(["compare", str(a), str(b), "--json"]) == 0
    res = json.loads(capsys.readouterr().out)
    assert res["kind"] == "bench" and res["notes"] == []
