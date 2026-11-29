"""Decider layer: ask ONE subquestion about ONE state, get ONE answer.

A decider is always a server the linter talks to over HTTP; whether it runs on
localhost or on another machine is only a matter of ``base_url``. The rest of
the linter only sees the :class:`Decider` protocol and the normalized
:class:`Answer`, so backends can be swapped without touching lint logic.

The interface takes exactly one question per call on purpose: subquestions are
never batched, so answers cannot influence each other.

Backends:

* ``systemone`` -- any server speaking the ``/v1/systemone`` protocol:
  TypeSafe (jev, needs an API key) or a local ``strands-decider serve``.

New backends (e.g. an LLM via Ollama) register a factory with
:func:`register_backend` and convert their output into an :class:`Answer`.
"""
from __future__ import annotations

import os

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

JSON = Any


@dataclass(frozen=True)
class Answer:
    """Backend-independent answer to one subquestion.

    ``value`` is the noul probability (0..1), the chosen label (choice) or the
    expected score (score). ``probabilities`` holds the per-label/per-level
    distribution where the backend provides one.
    """

    type: str  # "noul" | "choice" | "score"
    value: float | str
    confidence: float | None = None
    probabilities: dict[str, float] = field(default_factory=dict)
    model: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


class DeciderUnavailable(RuntimeError):
    """The decider server cannot be reached at all; asking further is pointless."""


class Decider(Protocol):
    def ask(self, state: JSON, name: str, question: Mapping[str, Any]) -> Answer:
        """Answer the single question ``{name: question}`` about ``state``.

        Raises :class:`DeciderUnavailable` if the server cannot be reached.
        """
        ...

    def close(self) -> None: ...


class SystemOneDecider:
    """Client for a ``/v1/systemone`` server (TypeSafe or strands-decider)."""

    def __init__(
        self,
        model: str,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 60.0,
        **client_options: Any,
    ):
        from typesafe_sdk import TypeSafeClient

        # A local strands-decider ignores the key, but the SDK requires one.
        # TypeSafe keeps reading it from TYPESAFE_API_KEY.
        if api_key is None and not os.environ.get("TYPESAFE_API_KEY", "").strip():
            api_key = "local"
        self._client = TypeSafeClient(
            model=model, base_url=base_url, api_key=api_key,
            timeout=timeout, **client_options,
        )

    def ask(self, state: JSON, name: str, question: Mapping[str, Any]) -> Answer:
        from typesafe_sdk import TypeSafeAPIConnectionError

        try:
            resp = self._client.system_one(
                state=state, questions={name: dict(question)})
        except TypeSafeAPIConnectionError as ex:
            raise DeciderUnavailable(str(ex)) from ex
        a = resp.answers[name]
        raw = a.model_dump(mode="json")
        if a.type == "noul":
            return Answer("noul", a.noul, model=resp.model, raw=raw)
        if a.type == "choice":
            return Answer("choice", a.choice, a.confidence,
                          dict(a.probabilities), resp.model, raw)
        return Answer("score", a.score, a.confidence,
                      {str(k): v for k, v in a.probabilities.items()},
                      resp.model, raw)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "SystemOneDecider":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


_BACKENDS: dict[str, Callable[..., Decider]] = {"systemone": SystemOneDecider}


def register_backend(kind: str, factory: Callable[..., Decider]) -> None:
    _BACKENDS[kind] = factory


def create_decider(kind: str = "systemone", **options: Any) -> Decider:
    """Create a decider, e.g. ``create_decider(model=..., base_url=...)``."""
    try:
        factory = _BACKENDS[kind]
    except KeyError:
        raise ValueError(
            f"unknown decider backend {kind!r} (known: {', '.join(_BACKENDS)})"
        ) from None
    return factory(**options)
