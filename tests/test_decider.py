import json

import httpx2
import pytest

from aaslint.decider import Answer, create_decider, register_backend

ANSWERS = {
    "isalt": {"type": "noul", "noul": 0.9},
    "kind": {"type": "choice", "choice": "a", "confidence": 0.8,
             "probabilities": {"a": 0.8, "b": 0.2}},
    "level": {"type": "score", "score": 1.2, "confidence": 0.7,
              "legend": {"0": "low", "1": "mid", "2": "high"},
              "probabilities": {"0": 0.1, "1": 0.6, "2": 0.3}},
}


def _server(requests):
    def handle(request):
        body = json.loads(request.content)
        requests.append((str(request.url), body))
        (name,) = body["questions"]
        return httpx2.Response(200, json={
            "model": body["model"], "usage": {}, "answers": {name: ANSWERS[name]}})
    return httpx2.MockTransport(handle)


def _decider(requests):
    return create_decider(model="m1", base_url="http://decider:8000",
                          transport=_server(requests))


def test_one_question_per_call_to_base_url():
    requests = []
    d = _decider(requests)
    d.ask({"x": 1}, "isalt", {"type": "noul", "instructions": "?"})
    d.ask({"x": 1}, "kind", {"type": "choice", "criteria": {"a": None, "b": None}})
    assert len(requests) == 2
    url, body = requests[0]
    assert url == "http://decider:8000/v1/systemone"
    assert body["state"] == {"x": 1}
    assert body["model"] == "m1"
    assert list(body["questions"]) == ["isalt"]


def test_answers_are_normalized():
    d = _decider([])
    noul = d.ask("s", "isalt", {"type": "noul"})
    choice = d.ask("s", "kind", {"type": "choice", "criteria": {"a": None, "b": None}})
    score = d.ask("s", "level", {"type": "score", "criteria": ["low", "mid", "high"]})
    assert noul == Answer("noul", 0.9, model="m1", raw=noul.raw)
    assert (choice.value, choice.confidence, choice.probabilities) == (
        "a", 0.8, {"a": 0.8, "b": 0.2})
    assert (score.value, score.probabilities["1"]) == (1.2, 0.6)


def test_unknown_backend():
    with pytest.raises(ValueError, match="unknown decider backend"):
        create_decider("nope")


def test_custom_backend():
    class Fixed:
        def __init__(self, value):
            self.value = value

        def ask(self, state, name, question):
            return Answer("noul", self.value)

        def close(self):
            pass

    register_backend("fixed", Fixed)
    assert create_decider("fixed", value=0.3).ask("s", "q", {}).value == 0.3


def test_decider_check(capsys):
    from aaslint.decidercheck import main as check_main

    class Probe:
        def __init__(self, **kwargs):
            pass

        def ask(self, state, name, question):
            assert question["type"] == "noul" and name == "is_temperature"
            return Answer("noul", 0.9, model="probe-model")

        def close(self):
            pass

    register_backend("probe", Probe)
    assert check_main(["--decider-backend", "probe", "--json"]) == 0
    res = json.loads(capsys.readouterr().out)
    assert res["ok"] and res["answer"] == {"type": "noul", "value": 0.9, "model": "probe-model"}


def test_decider_check_unreachable(capsys):
    from aaslint.decidercheck import main as check_main

    assert check_main(["--decider-url", "http://127.0.0.1:9", "--decider-timeout", "2",
                       "--json"]) == 2
    res = json.loads(capsys.readouterr().out)
    assert not res["ok"] and res["unreachable"]
