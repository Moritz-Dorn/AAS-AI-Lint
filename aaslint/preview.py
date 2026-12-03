"""``aaslint view``: show what the decider would see for one element.

    aaslint view model.json                      # list all elements (path, type)
    aaslint view model.json Sm.Coll              # list views that apply to it
    aaslint view model.json Sm.Coll my-view      # render my-view for Sm.Coll

``--json`` prints the same information as JSON (used by ``aaslint gui``).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .model import AasModel, ElementNode, ElementNotFound
from .views import ViewError, build_view, type_matches


def _walk(node: ElementNode):
    yield node
    for child in node.children:
        yield from _walk(child)


def _element(node: ElementNode) -> dict:
    return {"path": node.path, "model_type": node.model_type,
            "id_short": node.raw.get("idShort"), "semantic_id": node.get("semanticId")}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="aaslint view",
        description="Render a view for one element (no decider call)",
    )
    parser.add_argument("aas_file", help="Path to an AAS JSON file")
    parser.add_argument("element", nargs="?", help="Element path, e.g. Sm.Coll or Sm.List[0]")
    parser.add_argument("view", nargs="?", help="View id (file name in --views-dir without .json)")
    parser.add_argument("--views-dir", default="views")
    parser.add_argument("--lang", default="en", help="Preferred language for descriptions")
    parser.add_argument("--tag", default=None,
                        help="Use the test variant files test-<tag>-*.json")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of text")
    args = parser.parse_args(argv)

    model = AasModel.load(args.aas_file, lang=args.lang)

    if args.element is None:
        nodes = [node for sm in model.submodels for node in _walk(sm)]
        if args.json:
            print(json.dumps({"file": args.aas_file, "elements": [_element(n) for n in nodes]},
                             indent=2, ensure_ascii=False))
            return 0
        for node in nodes:
            print(f"{node.model_type:28s} {node.path}")
        return 0

    try:
        node = model.resolve(args.element)
    except ElementNotFound as ex:
        print(f"aaslint view: {ex}", file=sys.stderr)
        return 2

    from .cli import _load_views
    from .corpus import TagError, validate_tag

    try:
        validate_tag(args.tag, Path(args.views_dir), Path("questions"))
    except TagError as ex:
        print(f"aaslint view: {ex}", file=sys.stderr)
        return 2
    views, _ = _load_views(Path(args.views_dir), args.tag)

    if args.view is None:
        usable = [v for v in views.values() if type_matches(node.model_type, v.elementtype)]
        if args.json:
            print(json.dumps({"element": _element(node), "views": [
                {"id": v.id, "title": v.title, "elementtype": v.elementtype,
                 "source": v.source} for v in usable]}, indent=2, ensure_ascii=False))
            return 0
        print(f"{node.path} ({node.model_type}); applicable views:")
        for v in usable:
            print(f"  {v.id:36s} {v.title}")
        if not usable:
            print("  (none)")
        return 0

    view = views.get(args.view)
    if view is None:
        print(f"aaslint view: unknown view {args.view!r} (known: {', '.join(views)})",
              file=sys.stderr)
        return 2
    try:
        state = build_view(model, node.path, view)
    except ViewError as ex:
        print(f"aaslint view: {ex}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"element": _element(node), "view": view.id, "source": view.source,
                          "state": state}, indent=2, ensure_ascii=False))
        return 0
    if view.source and view.source != f"{view.id}.json":
        print(f"(view loaded from {view.source})", file=sys.stderr)
    print(json.dumps(state, indent=2, ensure_ascii=False))
    return 0
