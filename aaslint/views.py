"""Views: turn (AAS model, element id, view.json) into a state dict.

A view's ``pattern`` is a field mapping: every key of the resulting state
maps to a *value spec*:

* ``"$.idShort"``            selector evaluated against the current element
* ``"$.children[*].idShort"``  ``[*]`` maps over a list
* ``"$submodel.idShort"``    selectors may start with a ``$<field>`` hop
* ``"plain text"``           any string not starting with ``$`` is a literal
* ``"$$text"``               literal string starting with ``$``
* ``{"$each": "$.children", "map": {...}}``  one mapped dict per item
* ``{...}``                  nested mapping, ``[...]`` list of specs

Selector fields: raw AAS JSON keys plus the virtual fields ``path``,
``children``, ``parent``, ``submodel``, ``cardinality``, ``semanticId``
and language-resolved ``description``/``displayName``.
Selectors that hit nothing yield ``null``.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .model import AasModel, ElementNode, ElementNotFound

_TOKEN = re.compile(r"\.([A-Za-z_][\w]*)|\[\*\]|\$([A-Za-z_]\w*)")


class ViewError(ValueError):
    pass


@dataclass(frozen=True)
class View:
    id: str
    title: str
    elementtype: tuple[str, ...]
    filetype: str
    pattern: dict[str, Any]
    version: str | None = None
    source: str | None = None  # file name the view was loaded from


def load_view(path: str | Path) -> View:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except json.JSONDecodeError as e:
        raise ViewError(f"{path}: invalid JSON: {e}") from e
    missing = [k for k in ("id", "title", "elementtype", "Filetype", "pattern")
               if k not in data]
    if missing:
        raise ViewError(f"{path}: missing keys {missing}")
    if not isinstance(data["pattern"], dict):
        raise ViewError(f"{path}: pattern must be an object")
    types = data["elementtype"]
    if not isinstance(types, list) or not types:
        raise ViewError(f"{path}: elementtype must be a non-empty list")
    return View(data["id"], data["title"], tuple(types), data["Filetype"],
                data["pattern"], data.get("version"), Path(path).name)


def build_view(model: AasModel, element_id: str, view: View | str | Path) -> dict:
    """Resolve ``element_id`` and render ``view`` for it."""
    if not isinstance(view, View):
        view = load_view(view)
    node = model.resolve(element_id)
    if not type_matches(node.model_type, view.elementtype):
        raise ViewError(
            f"view {view.id!r} does not apply to {node.model_type} "
            f"(allowed: {', '.join(view.elementtype)})"
        )
    return _render(view.pattern, node)


# SubmodelElement is the abstract parent of everything below a submodel.
_ABSTRACT = {
    "SubmodelElement": None,  # any non-Submodel element
    "DataElement": {"Property", "MultiLanguageProperty", "Range", "Blob",
                    "File", "ReferenceElement"},
}


def type_matches(model_type: str, allowed: tuple[str, ...]) -> bool:
    """True if ``model_type`` is one of ``allowed`` or a subtype of an abstract one."""
    for a in allowed:
        if a == model_type:
            return True
        if a == "SubmodelElement" and model_type not in ("Submodel",
                                                          "AssetAdministrationShell"):
            return True
        if a in _ABSTRACT and _ABSTRACT[a] and model_type in _ABSTRACT[a]:
            return True
    return False


def _render(spec: Any, node: ElementNode) -> Any:
    if isinstance(spec, str):
        if spec.startswith("$$"):
            return spec[1:]
        if spec.startswith("$"):
            return _select(spec, node)
        return spec
    if isinstance(spec, dict):
        if "$each" in spec:
            if "map" not in spec:
                raise ViewError("'$each' needs a 'map'")
            items = _select(spec["$each"], node) or []
            return [_render(spec["map"], _as_node(i, node)) for i in items]
        return {k: _render(v, node) for k, v in spec.items()}
    if isinstance(spec, list):
        return [_render(v, node) for v in spec]
    return spec


def _as_node(item: Any, ctx: ElementNode) -> ElementNode:
    if isinstance(item, ElementNode):
        return item
    raise ViewError("'$each' must select elements (e.g. '$.children')")


def _select(selector: str, node: ElementNode) -> Any:
    pos = 0
    values: Any = node
    mapped = False  # True once [*] was applied: values is then a list
    while pos < len(selector):
        if selector[pos] == "$" and pos == 0 and not re.match(
                r"\$[A-Za-z_]", selector):
            pos = 1  # bare "$" = current element
            continue
        m = _TOKEN.match(selector, pos)
        if not m:
            raise ViewError(f"bad selector {selector!r} at {pos}")
        pos = m.end()
        if m.group(0) == "[*]":
            if mapped or not isinstance(values, list):
                raise ViewError(f"[*] needs a list in {selector!r}")
            mapped = True
            continue
        field_name = m.group(1) or m.group(2)
        if mapped:
            values = [_get(v, field_name) for v in values]
        else:
            values = _get(values, field_name)
    return values


def _get(obj: Any, name: str) -> Any:
    if obj is None:
        return None
    if isinstance(obj, ElementNode):
        return obj.get(name)
    if isinstance(obj, dict):
        return obj.get(name)
    raise ViewError(f"cannot read {name!r} from {type(obj).__name__}")


def pattern_problems(spec: Any, where: str = "pattern") -> list[str]:
    """Static check of a view pattern: selector syntax and ``$each`` shape.

    Returns human-readable problems with their location, e.g.
    ``pattern.children.$each: bad selector '$.chil dren' at 6``.
    """
    problems: list[str] = []
    if isinstance(spec, str):
        if spec.startswith("$") and not spec.startswith("$$"):
            err = _selector_syntax(spec)
            if err:
                problems.append(f"{where}: {err}")
    elif isinstance(spec, dict):
        if "$each" in spec:
            if "map" not in spec:
                problems.append(f"{where}: '$each' needs a 'map'")
            extra = set(spec) - {"$each", "map"}
            if extra:
                problems.append(
                    f"{where}: '$each' only allows 'map' next to it, found {sorted(extra)}")
            each = spec["$each"]
            if not (isinstance(each, str) and each.startswith("$")):
                problems.append(f"{where}.$each: must be a selector like '$.children'")
            else:
                problems += pattern_problems(each, f"{where}.$each")
            if "map" in spec:
                problems += pattern_problems(spec["map"], f"{where}.map")
        else:
            for key, value in spec.items():
                problems += pattern_problems(value, f"{where}.{key}")
    elif isinstance(spec, list):
        for i, value in enumerate(spec):
            problems += pattern_problems(value, f"{where}[{i}]")
    return problems


def _selector_syntax(selector: str) -> str | None:
    pos = 0
    if selector == "$" or (selector.startswith("$")
                           and not re.match(r"\$[A-Za-z_]", selector)):
        pos = 1
    stars = 0
    while pos < len(selector):
        m = _TOKEN.match(selector, pos)
        if not m:
            return f"bad selector {selector!r} at {pos}"
        if m.group(0) == "[*]":
            stars += 1
        pos = m.end()
    if stars > 1:
        return f"only one [*] is allowed in {selector!r}"
    return None


def has_value(node: ElementNode, selector: str) -> bool:
    """True if ``selector`` yields something other than null, "" or []."""
    value = _select(selector, node)
    return value not in (None, "", [], {})
