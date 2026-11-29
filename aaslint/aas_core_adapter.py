"""Bridge to aas-core3.1 with tolerant diagnostics.

The adapter keeps all external aas-core details in one place so the rest of the
project can stay focused on lint logic.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ValidationMessage:
    """A normalized diagnostics item produced while loading/verifying AAS."""

    source: str
    code: str
    message: str
    path: str | None = None
    severity: str = "warning"


@dataclass(frozen=True)
class ParseResult:
    """Result of parsing and verifying with aas-core."""

    environment: Any | None
    messages: tuple[ValidationMessage, ...]


def parse_and_verify(data: dict[str, Any]) -> ParseResult:
    """Try to parse and verify with aas-core3.1.

    The function is intentionally tolerant:
    * missing aas-core dependency -> warning message
    * parse failure -> error message
    * verify failures -> warning messages
    """
    try:
        from aas_core3_1 import jsonization, verification
    except ImportError:
        return ParseResult(
            environment=None,
            messages=(
                ValidationMessage(
                    source="aas-core",
                    code="dependency-missing",
                    message=(
                        "Package 'aas-core3.1' is not installed; skipped "
                        "AAS-core parse/verify"
                    ),
                    severity="warning",
                ),
            ),
        )

    try:
        env = jsonization.environment_from_jsonable(data)
    except Exception as ex:  # pragma: no cover - exact type depends on aas-core
        return ParseResult(
            environment=None,
            messages=(
                ValidationMessage(
                    source="aas-core",
                    code="parse-failed",
                    message=str(ex),
                    severity="error",
                ),
            ),
        )

    messages: list[ValidationMessage] = []
    for err in verification.verify(env):
        path = str(getattr(err, "path", "")) or None
        cause = str(getattr(err, "cause", "")) or str(err)
        messages.append(
            ValidationMessage(
                source="aas-core",
                code="verification-error",
                message=cause,
                path=path,
                severity="warning",
            )
        )

    return ParseResult(environment=env, messages=tuple(messages))
