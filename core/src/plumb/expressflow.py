"""Trace direct Express callbacks and calls into named local ES module exports."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from tree_sitter import Node

from plumb.entrypoints import EntryPoint, py_text, walk
from plumb.flow import MAX_STEPS, Flow, Step
from plumb.jsimports import JsResolver, js_parser_for


def _functions(root: Node, exported: bool) -> dict[str, Node]:
    names: dict[str, Node] = {}
    for child in root.named_children:
        if child.type == "export_statement":
            declaration = child.child_by_field_name("declaration")
            if not declaration:
                continue
            child = declaration
        elif exported:
            continue
        if child.type == "function_declaration":
            names[py_text(child.child_by_field_name("name"))] = child
        elif child.type in {"lexical_declaration", "variable_declaration"}:
            for item in child.named_children:
                value = item.child_by_field_name("value")
                if value and value.type in {"arrow_function", "function_expression"}:
                    names[py_text(item.child_by_field_name("name"))] = value
    return names


def trace_express(repo: Path, paths: set[str], routes: list[EntryPoint]) -> list[Flow]:
    resolver = JsResolver(paths, [])

    @lru_cache(maxsize=32)
    def root(path: str) -> Node:
        return js_parser_for(path).parse((repo / path).read_bytes()).root_node

    flows: list[Flow] = []
    for path in sorted({r.path for r in routes}):
        module = root(path)
        local = _functions(module, False)
        bindings: dict[str, tuple[str, Node]] = {k: (path, v) for k, v in local.items()}
        for statement in module.named_children:
            if statement.type != "import_statement":
                continue
            spec = py_text(statement.child_by_field_name("source")).strip("'\"")
            target = resolver.resolve(path, spec)
            if not target or target not in paths:
                continue
            exports = _functions(root(target), True)
            for item in walk(statement):
                if item.type != "import_specifier":
                    continue
                name = py_text(item.child_by_field_name("name"))
                alias = py_text(item.child_by_field_name("alias")) or name
                if name in exports:
                    bindings[alias] = (target, exports[name])
        for call in walk(module):
            if call.type != "call_expression":
                continue
            args = call.child_by_field_name("arguments")
            if not args or len(args.named_children) < 2:
                continue
            function = py_text(call.child_by_field_name("function"))
            obj, _, verb = function.rpartition(".")
            suffix = py_text(args.named_children[0]).strip("'\"")
            if not suffix.startswith("/"):
                continue
            matching = [
                r
                for r in routes
                if r.path == path
                and r.line == call.start_point.row + 1
                and r.router == obj
                and r.name.split(" ", 1)[0] == ("ANY" if verb == "all" else verb.upper())
                and r.name.rstrip("/").endswith(suffix.rstrip("/"))
            ]
            if len(matching) != 1:
                continue
            handler = args.named_children[-1]
            location = path
            title = "inline handler"
            if handler.type == "identifier" and py_text(handler) in bindings:
                title = py_text(handler)
                location, handler = bindings[title]
            elif handler.type not in {"arrow_function", "function_expression"}:
                continue
            steps = [Step(location, handler.start_point.row + 1, title)]
            if location == path:
                seen: set[str] = set()
                for child in walk(handler):
                    if child.type != "call_expression":
                        continue
                    name = py_text(child.child_by_field_name("function"))
                    if name not in bindings or name in seen:
                        continue
                    source, definition = bindings[name]
                    steps.append(Step(source, definition.start_point.row + 1, name, caller=0))
                    seen.add(name)
                    if len(steps) >= MAX_STEPS:
                        break
            flows.append(Flow(matching[0], tuple(steps), ()))
    return flows
