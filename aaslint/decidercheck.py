"""``aaslint decider-check``: ask the decider one fixed probe question.

A smoke test for the decider endpoint: is it reachable, which model answers,
how long does one call take. Uses the same decider layer as a lint run.

    aaslint decider-check --decider-url http://localhost:8000
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from .decider import DeciderUnavailable, create_decider

PROBE_STATE = {"element": {"idShort": "MaxTemperature", "modelType": "Property",
                           "description": "Highest permitted operating temperature"}}
PROBE_NAME = "is_temperature"
PROBE_QUESTION = {
    "type": "noul",
    "instructions": "Does element.idShort together with element.description name a temperature?",
    "criteria": {"true": "The element is a temperature.",
                 "false": "The element is something else."},
}


def check(backend: str, url: str, model: str, timeout: float) -> dict:
    out = {"ok": False, "backend": backend, "url": url, "model": model}
    start = time.monotonic()
    try:
        decider = create_decider(backend, model=model, base_url=url, timeout=timeout)
    except ValueError as ex:  # unknown backend
        return {**out, "error": str(ex)}
    try:
        answer = decider.ask(PROBE_STATE, PROBE_NAME, PROBE_QUESTION)
        out.update(ok=True, answer={"type": answer.type, "value": answer.value,
                                    "model": answer.model})
    except DeciderUnavailable as ex:
        out.update(error=f"not reachable: {ex}", unreachable=True)
    except Exception as ex:  # reachable, but the call failed
        out.update(error=f"{type(ex).__name__}: {ex}")
    finally:
        decider.close()
    out["seconds"] = round(time.monotonic() - start, 2)
    return out


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="aaslint decider-check",
                                     description="Ask the decider one probe question")
    parser.add_argument("--decider-url", default="http://localhost:8000")
    parser.add_argument("--decider-model", default="strands-decider-2B-qwen3.5-v1-2610")
    parser.add_argument("--decider-backend", default="systemone")
    parser.add_argument("--decider-timeout", type=float, default=120.0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    res = check(args.decider_backend, args.decider_url, args.decider_model,
                args.decider_timeout)
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    elif res["ok"]:
        a = res["answer"]
        print(f"ok: {a['model'] or res['model']} answered {a['value']!r} "
              f"in {res['seconds']} s")
    else:
        print(f"aaslint decider-check: {res['error']}", file=sys.stderr)
    return 0 if res["ok"] else 2
