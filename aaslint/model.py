"""Minimal navigable wrapper around an AAS v3 JSON file."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .aas_core_adapter import ValidationMessage, parse_and_verify

_SEGMENT = re.compile(r"^(?P<name>[^\[\]]*)(?P<idx>(\[\d+\])*)$")


class ElementNotFound(LookupError):
    pass


@dataclass(eq=False)
class ElementNode:
    """A Submodel or SubmodelElement with a link to its parent."""

    raw: dict[str, Any]
    parent: "ElementNode | None" = None
    submodel: "ElementNode | None" = None
    # idShort for named elements, "[n]" for list members
    segment: str = ""
    lang: str = "en"
    _children: list["ElementNode"] | None = field(default=None, repr=False)

    @property
    def model_type(self) -> str:
        return self.raw.get("modelType", "")

    @property
    def path(self) -> str:
        parts: list[str] = []
        node: ElementNode | None = self
        while node is not None:
            parts.append(node.segment)
            node = node.parent
        out = ""
        for p in reversed(parts):
            out += p if (p.startswith("[") or not out) else "." + p
        return out

    @property
    def children(self) -> list["ElementNode"]:
        if self._children is None:
            self._children = self._build_children()
        return self._children

    def _build_children(self) -> list["ElementNode"]:
        t = self.model_type
        if t == "Submodel":
            items = self.raw.get("submodelElements", [])
        elif t == "SubmodelElementCollection":
            items = self.raw.get("value", [])
        elif t == "SubmodelElementList":
            items = self.raw.get("value", [])
        elif t == "Entity":
            items = self.raw.get("statements", [])
        elif t == "AnnotatedRelationshipElement":
            items = self.raw.get("annotations", [])
        else:
            items = []
        is_list = t == "SubmodelElementList"
        sub = self if t == "Submodel" else self.submodel
        return [
            ElementNode(
                raw=item,
                parent=self,
                submodel=sub,
                segment=f"[{i}]" if is_list else item.get("idShort", f"[{i}]"),
                lang=self.lang,
            )
            for i, item in enumerate(items)
        ]

    def text(self, key: str) -> str | None:
        """Language string (description/displayName) in preferred language."""
        value = self.raw.get(key)
        if not value:
            return None
        if isinstance(value, str):
            return value
        for entry in value:
            if entry.get("language") == self.lang:
                return entry.get("text")
        return value[0].get("text")

    def qualifier(self, qtype: str) -> str | None:
        for q in self.raw.get("qualifiers", []):
            if q.get("type") == qtype:
                return q.get("value")
        return None

    def get(self, name: str) -> Any:
        """Field access used by view selectors. Virtual fields first."""
        if name == "children":
            return self.children
        if name == "parent":
            return self.parent
        if name == "submodel":
            return self.submodel
        if name == "path":
            return self.path
        if name == "modelType":
            return self.model_type
        if name in ("description", "displayName"):
            return self.text(name)
        if name == "cardinality":
            return self.qualifier("Cardinality")
        if name == "semanticId":
            keys = (self.raw.get("semanticId") or {}).get("keys", [])
            return keys[-1]["value"] if keys else None
        return self.raw.get(name)


class AasModel:
    def __init__(
        self,
        data: dict[str, Any],
        lang: str = "en",
        validation_messages: tuple[ValidationMessage, ...] = (),
    ):
        self.data = data
        self.lang = lang
        self.validation_messages = validation_messages
        self.submodels = [
            ElementNode(raw=sm, segment=sm.get("idShort", ""), lang=lang)
            for sm in data.get("submodels", [])
        ]
        for sm in self.submodels:
            sm.submodel = sm

    @classmethod
    def load(cls, path: str | Path, lang: str = "en") -> "AasModel":
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)

        parsed = parse_and_verify(data)
        if parsed.environment is not None:
            try:
                from aas_core3_1 import jsonization

                canonical = jsonization.to_jsonable(parsed.environment)
            except Exception:  # pragma: no cover - defensive fallback
                canonical = data
        else:
            canonical = data

        return cls(
            canonical,
            lang=lang,
            validation_messages=parsed.messages,
        )

    def resolve(self, element_id: str) -> ElementNode:
        """Resolve an idShort path to a node.

        The first segment is the submodel (idShort or full id), e.g.
        ``Sizing.TransformationMechanism.Fan`` or ``Coll.List[0]``.
        A submodel ``id`` (URL, may contain dots) is accepted as prefix.
        """
        sm, rest = self._split_submodel(element_id)
        node = sm
        if not rest:
            return node
        for seg in rest.split("."):
            node = self._step(node, seg, element_id)
        return node

    def _split_submodel(self, element_id: str) -> tuple[ElementNode, str]:
        for sm in self.submodels:
            sid = sm.raw.get("id", "")
            if sid and (element_id == sid or element_id.startswith(sid + ".")):
                return sm, element_id[len(sid) + 1:]
        head, _, rest = element_id.partition(".")
        head = head.split("[")[0]
        for sm in self.submodels:
            if sm.raw.get("idShort") == head:
                return sm, rest
        raise ElementNotFound(f"no submodel matches {element_id!r}")

    @staticmethod
    def _step(node: ElementNode, seg: str, full: str) -> ElementNode:
        m = _SEGMENT.match(seg)
        if not m or not seg:
            raise ElementNotFound(f"bad path segment {seg!r} in {full!r}")
        name = m["name"]
        if name:
            for c in node.children:
                if c.segment == name:
                    node = c
                    break
            else:
                raise ElementNotFound(f"{name!r} not found under {node.path!r}")
        for idx in re.findall(r"\[(\d+)\]", m["idx"]):
            i = int(idx)
            if node.model_type != "SubmodelElementList" or i >= len(node.children):
                raise ElementNotFound(f"index [{i}] invalid under {node.path!r}")
            node = node.children[i]
        return node
