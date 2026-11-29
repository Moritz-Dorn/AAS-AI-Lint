import json
from pathlib import Path

from aaslint.cli import main


def _write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _fixture_files(root: Path) -> tuple[Path, Path, Path]:
    aas_file = root / "model.json"
    views_dir = root / "views"
    questions_dir = root / "questions"

    _write_json(
        aas_file,
        {
            "submodels": [
                {
                    "modelType": "Submodel",
                    "id": "https://example.com/sm/1.0",
                    "idShort": "Sm",
                    "submodelElements": [
                        {
                            "modelType": "SubmodelElementCollection",
                            "idShort": "Coll",
                            "value": [],
                        }
                    ],
                }
            ]
        },
    )

    _write_json(
        views_dir / "element-view.json",
        {
            "id": "element-view",
            "title": "Element View",
            "elementtype": ["SubmodelElementCollection"],
            "Filetype": "json",
            "pattern": {"path": "$.path"},
        },
    )

    _write_json(
        questions_dir / "q.json",
        {
            "id": "q1",
            "title": "question set",
            "Candidate": "SubmodelElementCollection",
            "questions": [
                {
                    "id": "1",
                    "name": "view state",
                    "view": "element-view",
                    "question": {
                        "x": {
                            "type": "noul",
                            "instructions": "dummy",
                            "criteria": {"true": "t", "false": "f"},
                        }
                    },
                }
            ],
        },
    )

    return aas_file, questions_dir, views_dir


def test_cli_default_mode_prints_report(tmp_path, capsys):
    aas_file, questions_dir, views_dir = _fixture_files(tmp_path)

    rc = main(
        [
            str(aas_file),
            "--questions-dir",
            str(questions_dir),
            "--views-dir",
            str(views_dir),
        ]
    )
    assert rc == 0
    output = json.loads(capsys.readouterr().out)
    assert output["elements_with_views"] == 1
    assert output["generated_views"] == 1
    assert output["view_usages"] == 1
    assert output["recommendations"][0]["element_id"] == "Sm.Coll"


def test_cli_run_mode_writes_artifacts(tmp_path, capsys):
    aas_file, questions_dir, views_dir = _fixture_files(tmp_path)
    runs_dir = tmp_path / "runs"

    rc = main(
        [
            str(aas_file),
            "--questions-dir",
            str(questions_dir),
            "--views-dir",
            str(views_dir),
            "--runs-dir",
            str(runs_dir),
            "--run",
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "Run artifacts written to:" in out

    run_dirs = [p for p in runs_dir.iterdir() if p.is_dir()]
    assert len(run_dirs) == 1
    run_dir = run_dirs[0]

    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["generated_views"] == 1
    assert summary["view_usages"] == 1
    assert summary["candidates"][0]["candidate_id"] == "Sm.Coll"
    assert summary["candidates"][0]["candidate_type"] == "SubmodelElementCollection"

    candidate_dir = run_dir / "candidates" / "Sm.Coll"
    metadata = json.loads((candidate_dir / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["candidate_id"] == "Sm.Coll"

    view_files = list((candidate_dir / "views").glob("*.json"))
    assert len(view_files) == 1
    payload = json.loads(view_files[0].read_text(encoding="utf-8"))
    assert payload["state"]["path"] == "Sm.Coll"
    assert payload["subquestion_ids"] == ["1"]


def test_cli_run_mode_dedupes_identical_views_and_merges_usage(tmp_path, capsys):
    aas_file, questions_dir, views_dir = _fixture_files(tmp_path)
    # Add a second subquestion reusing the same view on the same candidate.
    q_path = questions_dir / "q.json"
    q_doc = json.loads(q_path.read_text(encoding="utf-8"))
    q_doc["questions"].append(
        {
            "id": "2",
            "name": "same view again",
            "view": "element-view",
            "question": {
                "y": {
                    "type": "choice",
                    "instructions": "dummy",
                    "criteria": {"a": "A", "b": "B"},
                }
            },
        }
    )
    q_path.write_text(json.dumps(q_doc), encoding="utf-8")

    runs_dir = tmp_path / "runs"
    rc = main(
        [
            str(aas_file),
            "--questions-dir",
            str(questions_dir),
            "--views-dir",
            str(views_dir),
            "--runs-dir",
            str(runs_dir),
            "--run",
        ]
    )
    assert rc == 0
    _ = capsys.readouterr().out

    run_dir = [p for p in runs_dir.iterdir() if p.is_dir()][0]
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["generated_views"] == 1
    assert summary["view_usages"] == 2

    view_files = list((run_dir / "candidates" / "Sm.Coll" / "views").glob("*.json"))
    assert len(view_files) == 1
    payload = json.loads(view_files[0].read_text(encoding="utf-8"))
    assert payload["subquestion_ids"] == ["1", "2"]
    assert len(payload["used_by"]) == 2


def test_cli_skips_invalid_question_json(tmp_path, capsys):
    aas_file, questions_dir, views_dir = _fixture_files(tmp_path)
    (questions_dir / "broken.json").write_text('{"id":"x"', encoding="utf-8")

    rc = main(
        [
            str(aas_file),
            "--questions-dir",
            str(questions_dir),
            "--views-dir",
            str(views_dir),
        ]
    )
    assert rc == 0
    output = json.loads(capsys.readouterr().out)
    assert any("invalid question 'broken.json'" in w for w in output["warnings"])
    assert output["generated_views"] == 1


def test_cli_dedupes_missing_view_warning_per_subquestion(tmp_path, capsys):
    aas_file, questions_dir, views_dir = _fixture_files(tmp_path)

    _write_json(
        questions_dir / "missing-view.json",
        {
            "id": "q-missing",
            "title": "missing view",
            "Candidate": "SubmodelElement",
            "questions": [
                {
                    "id": "a",
                    "name": "no view",
                    "view": "",
                    "question": {
                        "x": {
                            "type": "noul",
                            "instructions": "dummy",
                            "criteria": {"true": "t", "false": "f"},
                        }
                    },
                }
            ],
        },
    )

    rc = main(
        [
            str(aas_file),
            "--questions-dir",
            str(questions_dir),
            "--views-dir",
            str(views_dir),
        ]
    )
    assert rc == 0
    output = json.loads(capsys.readouterr().out)
    matches = [w for w in output["warnings"] if "q-missing" in w and "has no view" in w]
    assert len(matches) == 1


def test_cli_requires_view_id_reference(tmp_path, capsys):
    aas_file, questions_dir, views_dir = _fixture_files(tmp_path)

    _write_json(
        questions_dir / "bad-ref.json",
        {
            "id": "q-bad-ref",
            "title": "bad ref",
            "Candidate": "SubmodelElementCollection",
            "questions": [
                {
                    "id": "x",
                    "name": "uses title instead of id",
                    "view": "Element View",
                    "question": {
                        "x": {
                            "type": "noul",
                            "instructions": "dummy",
                            "criteria": {"true": "t", "false": "f"},
                        }
                    },
                }
            ],
        },
    )

    rc = main(
        [
            str(aas_file),
            "--questions-dir",
            str(questions_dir),
            "--views-dir",
            str(views_dir),
        ]
    )
    assert rc == 0
    output = json.loads(capsys.readouterr().out)
    assert any(
        "q-bad-ref" in w and "unknown view id 'Element View'" in w
        for w in output["warnings"]
    )


class _FakeDecider:
    calls: list = []

    def __init__(self, model, base_url, timeout):
        self.model = model

    def ask(self, state, name, question):
        from aaslint.decider import Answer

        _FakeDecider.calls.append((state, name, question))
        if question.get("instructions") == "boom":
            raise RuntimeError("server down")
        return Answer("noul", 0.75, model=self.model)

    def close(self):
        pass


def _decider_args(tmp_path):
    from aaslint.decider import register_backend

    register_backend("fake", _FakeDecider)
    _FakeDecider.calls = []
    aas_file, questions_dir, views_dir = _fixture_files(tmp_path)
    # second subquestion on the same view: must still be its own call
    q_path = questions_dir / "q.json"
    q_doc = json.loads(q_path.read_text(encoding="utf-8"))
    q_doc["Activation"] = "(#1 + #2) / 2"
    q_doc["questions"].append({
        "id": "2", "name": "same view", "view": "element-view",
        "question": {"y": {"type": "noul", "instructions": "boom"}},
    })
    q_path.write_text(json.dumps(q_doc), encoding="utf-8")
    return [
        str(aas_file), "--questions-dir", str(questions_dir),
        "--views-dir", str(views_dir), "--decider-backend", "fake",
        "--decider-url", "http://decider:8000", "--decider-model", "m1",
    ]


def test_cli_without_decider_url_makes_no_calls(tmp_path, capsys):
    args = _decider_args(tmp_path)
    rc = main(args[: args.index("--decider-backend")])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert _FakeDecider.calls == []
    assert out["decider"] is None
    assert out["decider_calls"] == 0
    assert out["question_runs"][0]["subquestions"][0]["answer"] is None


def test_cli_asks_decider_once_per_subquestion(tmp_path, capsys):
    rc = main(_decider_args(tmp_path))
    assert rc == 0
    out = json.loads(capsys.readouterr().out)

    assert [c[1] for c in _FakeDecider.calls] == ["x", "y"]
    assert _FakeDecider.calls[0][0] == {"path": "Sm.Coll"}
    assert out["decider"]["model"] == "m1"
    assert out["decider_calls"] == 2

    (qrun,) = out["question_runs"]
    assert (qrun["question_set_id"], qrun["candidate_id"]) == ("q1", "Sm.Coll")
    ok, failed = qrun["subquestions"]
    assert ok["answer"]["value"] == 0.75 and ok["error"] is None
    assert failed["answer"] is None and "server down" in failed["error"]
    assert any("decider failed" in w for w in out["warnings"])


def test_cli_run_mode_writes_question_runs(tmp_path, capsys):
    runs_dir = tmp_path / "runs"
    rc = main(_decider_args(tmp_path) + ["--runs-dir", str(runs_dir), "--run"])
    assert rc == 0
    (run_dir,) = [p for p in runs_dir.iterdir() if p.is_dir()]
    payload = json.loads(
        (run_dir / "questions" / "q1" / "Sm.Coll.json").read_text(encoding="utf-8")
    )
    assert payload["subquestions"][0]["state"] == {"path": "Sm.Coll"}
    assert payload["subquestions"][0]["answer"]["value"] == 0.75
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["decider_calls"] == 2
    assert summary["question_runs"] == 1


def test_cli_stops_when_decider_unreachable(tmp_path, capsys):
    from aaslint.decider import DeciderUnavailable

    class Down(_FakeDecider):
        def ask(self, state, name, question):
            _FakeDecider.calls.append(name)
            raise DeciderUnavailable("connection refused")

    from aaslint.decider import register_backend

    args = _decider_args(tmp_path)
    register_backend("down", Down)
    args[args.index("fake")] = "down"
    assert main(args) == 2
    assert _FakeDecider.calls == ["x"]
    assert "not reachable" in capsys.readouterr().err


def test_cli_evaluates_activation_with_terms(tmp_path, capsys):
    args = _decider_args(tmp_path)
    q_path = tmp_path / "questions" / "q.json"
    q_doc = json.loads(q_path.read_text(encoding="utf-8"))
    q_doc["questions"][1]["question"]["y"]["instructions"] = "fine"
    q_path.write_text(json.dumps(q_doc), encoding="utf-8")

    assert main(args) == 0
    (qrun,) = json.loads(capsys.readouterr().out)["question_runs"]
    act = qrun["activation"]
    assert act["formula"] == "(#1 + #2) / 2"
    assert act["terms"]["#1"] == {"certainty": 0.5, "p": 0.75}
    assert act["value"] == 0.5
    assert act["error"] is None


def test_cli_activation_error_when_an_answer_is_missing(tmp_path, capsys):
    assert main(_decider_args(tmp_path)) == 0  # subquestion 2 fails ("boom")
    (qrun,) = json.loads(capsys.readouterr().out)["question_runs"]
    assert qrun["activation"]["value"] is None
    assert "no answer for subquestion #2" in qrun["activation"]["error"]


def test_cli_warns_about_invalid_activation(tmp_path, capsys):
    args = _decider_args(tmp_path)
    q_path = tmp_path / "questions" / "q.json"
    q_doc = json.loads(q_path.read_text(encoding="utf-8"))
    q_doc["Activation"] = "#1"
    q_path.write_text(json.dumps(q_doc), encoding="utf-8")

    assert main(args) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["question_runs"][0]["activation"] is None
    assert any("invalid Activation" in w and "missing: #2" in w for w in out["warnings"])


def _stored_run(tmp_path, capsys):
    args = _decider_args(tmp_path)
    q_path = tmp_path / "questions" / "q.json"
    q_doc = json.loads(q_path.read_text(encoding="utf-8"))
    q_doc["questions"][1]["question"]["y"]["instructions"] = "fine"
    q_path.write_text(json.dumps(q_doc), encoding="utf-8")
    runs_dir = tmp_path / "runs"
    assert main(args + ["--runs-dir", str(runs_dir), "--run"]) == 0
    capsys.readouterr()
    (run_dir,) = [p for p in runs_dir.iterdir() if p.is_dir()]
    return run_dir, q_path


def test_rescore_uses_current_activation_without_decider(tmp_path, capsys):
    run_dir, q_path = _stored_run(tmp_path, capsys)
    q_doc = json.loads(q_path.read_text(encoding="utf-8"))
    q_doc["Activation"] = "p(#1) * p(#2)"
    q_path.write_text(json.dumps(q_doc), encoding="utf-8")
    _FakeDecider.calls = []

    assert main(["rescore", str(run_dir), "--questions-dir", str(q_path.parent)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert _FakeDecider.calls == []
    (r,) = out["results"]
    assert r["candidate_id"] == "Sm.Coll"
    assert r["activation"]["value"] == 0.75 * 0.75


def test_rescore_with_formula_override_and_table(tmp_path, capsys):
    run_dir, q_path = _stored_run(tmp_path, capsys)
    args = ["rescore", str(run_dir), "--questions-dir", str(q_path.parent),
            "--activation", "#1 + #2"]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["results"][0]["activation"]["value"] == 1.0
    assert main(args + ["--table"]) == 0
    table = capsys.readouterr().out
    assert "#1 + #2" in table and "Sm.Coll" in table and "#1=0.50/0.75" in table


def test_rescore_refuses_changed_subquestions(tmp_path, capsys):
    run_dir, q_path = _stored_run(tmp_path, capsys)
    q_doc = json.loads(q_path.read_text(encoding="utf-8"))
    q_doc["questions"][0]["question"]["x"]["instructions"] = "changed"
    q_path.write_text(json.dumps(q_doc), encoding="utf-8")

    assert main(["rescore", str(run_dir), "--questions-dir", str(q_path.parent)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["results"] == []
    assert "subquestions changed since the run" in out["warnings"][0]
