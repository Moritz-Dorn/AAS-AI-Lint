import json
import shutil
from pathlib import Path

import pytest

from aaslint.bench import Case, metrics, roc_auc
from aaslint.cli import main
from aaslint.decider import Answer, register_backend

ROOT = Path(__file__).resolve().parents[1]


def test_roc_auc():
    assert roc_auc([0.9, 0.8], [0.1, 0.2]) == 1.0
    assert roc_auc([0.1], [0.9]) == 0.0
    assert roc_auc([0.5], [0.5]) == 0.5
    assert roc_auc([], [0.1]) is None


def test_metrics_at_threshold():
    cases = [Case("c", "unexpected", True, f"p{i}", "x", Path("."), score=s)
             for i, s in enumerate([0.9, 0.6, 0.2])]
    cases += [Case("c", "expected", False, f"n{i}", "y", Path("."), score=s)
              for i, s in enumerate([0.1, 0.7])]
    cases.append(Case("c", "expected", False, "failed", "y", Path(".")))
    m = metrics(cases, 0.5)
    assert (m["positives"], m["negatives"], m["failed"]) == (3, 2, 1)
    assert m["recall"] == pytest.approx(2 / 3)
    assert m["false_positive_rate"] == 0.5
    assert m["balanced_accuracy"] == pytest.approx((2 / 3 + 0.5) / 2)
    assert m["roc_auc"] == pytest.approx(4 / 6)


class _Oracle:
    """Fake decider: an idShort containing 'BAD' does not fit its description."""

    calls = 0

    def __init__(self, model, base_url, timeout):
        pass

    def ask(self, state, name, question):
        _Oracle.calls += 1
        bad = "BAD" in state["element"]["idShort"]
        if name == "same_meaning":
            return Answer("noul", 0.1 if bad else 0.9)
        return Answer("noul", 0.9 if bad else 0.1)

    def close(self):
        pass


def _case(root, label, name, id_short):
    model = {"submodels": [{
        "modelType": "Submodel", "id": "urn:sm",
        "submodelElements": [{
            "modelType": "Property", "idShort": id_short, "valueType": "xs:string",
            "description": [{"language": "en", "text": "Maximum voltage"}],
        }],
    }]}
    path = root / "description_to_id_short" / label / name / "model.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(model), encoding="utf-8")


@pytest.fixture
def bench_repo(tmp_path, monkeypatch):
    for d in ("questions", "views"):
        shutil.copytree(ROOT / d, tmp_path / d, ignore=shutil.ignore_patterns("test-*"))
    data = tmp_path / "data"
    _case(data, "unexpected", "inversion_a", "BAD_min_voltage")
    _case(data, "unexpected", "inversion_b", "BAD_other")
    _case(data, "unexpected", "all_joined_together", "BAD_x")
    _case(data, "expected", "match_a", "max_voltage")
    _case(data, "expected", "match_b", "maximum_voltage")
    (tmp_path / "bench.json").write_text(json.dumps({
        "id": "tiny", "root": "data", "exclude": ["all_joined_together"],
        "checks": {"description_to_id_short": {
            "question_set": "semantic.description-to-id-short",
            "categories": ["inversion", "match"]}},
    }), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    register_backend("oracle", _Oracle)
    _Oracle.calls = 0
    return tmp_path


def test_bench_without_decider_checks_coverage(bench_repo, capsys):
    assert main(["bench", "bench.json"]) == 0
    out = capsys.readouterr().out
    assert "4 cases, 4 with exactly one candidate" in out
    assert _Oracle.calls == 0


def test_bench_with_decider_reports_metrics_and_artifacts(bench_repo, capsys):
    rc = main(["bench", "bench.json", "--decider-backend", "oracle",
               "--decider-url", "http://x", "--runs-dir", "runs", "--json"])
    assert rc == 0
    rep = json.loads(capsys.readouterr().out)
    m = rep["checks"]["description_to_id_short"]
    assert (m["positives"], m["negatives"], m["failed"]) == (2, 2, 0)
    assert m["roc_auc"] == 1.0
    assert m["balanced_accuracy"] == 1.0
    assert m["categories"]["unexpected/inversion"] == {
        "cases": 2, "flagged": 2, "mean_score": pytest.approx(0.8)}
    assert _Oracle.calls == 4 * 2  # one call per subquestion, excluded case skipped

    (run_dir,) = (bench_repo / "runs").iterdir()
    case = json.loads((run_dir / "cases" / "description_to_id_short" / "unexpected"
                       / "inversion_a.json").read_text(encoding="utf-8"))
    assert case["score"] == pytest.approx(0.8)
    assert case["corpus_version"] == "0.1.0"
    assert case["question_runs"][0]["question_set_version"] == "0.1.0"
    assert case["question_runs"][0]["subquestions"][0]["state"]["element"]["idShort"] \
        == "BAD_min_voltage"
    saved = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    fp = saved["question_sets"]["semantic.description-to-id-short"]
    assert saved["run"]["files"]["questions"]["semantic.description-to-id-short"] \
        == "description-id-short.json"
    assert saved["run"]["corpus_id"].startswith("0.1.0")
    assert saved["benchmark_role"] == "dev"
    assert len(fp["sha256"]) == 16
    assert set(fp["views"]) == {"description-and-id-short"}
    assert "commit" in saved["git"]


def test_bench_unknown_check(bench_repo):
    with pytest.raises(SystemExit, match="unknown check 'nope'"):
        main(["bench", "bench.json", "--check", "nope"])


@pytest.mark.skipif(not (ROOT / "data" / "aas-smt-semantic-quality").exists(),
                    reason="dataset not present")
def test_shipped_benchmark_covers_every_case(capsys, monkeypatch):
    monkeypatch.chdir(ROOT)
    assert main(["bench", "benchmarks/aas-smt-semantic-quality.json"]) == 0
    assert "169 cases, 169 with exactly one candidate" in capsys.readouterr().out
