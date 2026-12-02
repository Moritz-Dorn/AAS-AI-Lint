"""Which question and view files a run loads: released files or a test variant.

A test variant is a copy of a released file named ``test-<tag>-<file name>``
next to the original, e.g. ``questions/test-scale-cd-unit.json`` for
``questions/cd-unit.json``. Without a tag the released files are loaded and
all ``test-*`` files are ignored. With ``--tag scale`` every original that has a
``test-scale-`` copy is replaced by it; ``test-scale-`` files without an
original are added. Variants of other tags are ignored.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

TAG_RE = re.compile(r"^[A-Za-z0-9_]+$")
_VARIANT = re.compile(r"^test-(?P<tag>[A-Za-z0-9_]+)-(?P<name>.+\.json)$")


class TagError(ValueError):
    pass


@dataclass(frozen=True)
class CorpusFile:
    path: Path
    replaces: Path | None = None  # the released file this variant replaces
    tag: str | None = None

    @property
    def is_variant(self) -> bool:
        return self.tag is not None

    @property
    def name(self) -> str:
        """File name without the ``test-<tag>-`` prefix."""
        m = _VARIANT.match(self.path.name)
        return m["name"] if m else self.path.name


def parse_variant(path: Path) -> tuple[str, str] | None:
    """``(tag, original file name)`` for a ``test-<tag>-<name>`` file."""
    m = _VARIANT.match(path.name)
    return (m["tag"], m["name"]) if m else None


def is_test_file(path: Path) -> bool:
    return path.name.startswith("test-")


def malformed_test_files(directory: Path) -> list[Path]:
    return [p for p in sorted(directory.glob("test-*.json")) if parse_variant(p) is None]


def known_tags(*directories: Path) -> dict[str, int]:
    """``{tag: number of files}`` over all given directories."""
    tags: dict[str, int] = {}
    for d in directories:
        for p in sorted(d.glob("test-*.json")):
            parsed = parse_variant(p)
            if parsed:
                tags[parsed[0]] = tags.get(parsed[0], 0) + 1
    return tags


def validate_tag(tag: str | None, *directories: Path) -> None:
    """Raise :class:`TagError` for a malformed or unknown tag."""
    if tag is None:
        return
    if not TAG_RE.match(tag):
        raise TagError(f"tag {tag!r} may only contain letters, digits and '_'")
    tags = known_tags(*directories)
    if tag not in tags:
        known = ", ".join(sorted(tags)) or "none"
        raise TagError(
            f"no test-{tag}-*.json files found (known tags: {known})")


def corpus_files(directory: Path, tag: str | None = None) -> list[CorpusFile]:
    """The files a run loads from ``directory``, in name order."""
    released = [p for p in sorted(directory.glob("*.json")) if not is_test_file(p)]
    if tag is None:
        return [CorpusFile(p) for p in released]
    variants = {}
    for p in sorted(directory.glob(f"test-{tag}-*.json")):
        parsed = parse_variant(p)
        if parsed and parsed[0] == tag:
            variants[parsed[1]] = p
    out = []
    for p in released:
        v = variants.pop(p.name, None)
        out.append(CorpusFile(v, replaces=p, tag=tag) if v else CorpusFile(p))
    out += [CorpusFile(p, tag=tag) for _, p in sorted(variants.items())]
    return sorted(out, key=lambda f: f.name)
