"""Trace direct Express callbacks and calls into named local ES module exports."""

from __future__ import annotations

from pathlib import Path

from plumb.entrypoints import EntryPoint, py_text, walk
from plumb.flow import MAX_DEPTH, MAX_STEPS, Flow, Step
from plumb.jsimports import JsResolver
from plumb.jsmodules import Modules, body_nodes, shadowed


def trace_express(
    repo: Path, paths: set[str], routes: list[EntryPoint], resolver: JsResolver | None = None
) -> list[Flow]:
    modules = Modules(repo, paths, resolver or JsResolver(paths, []))
    flows: list[Flow] = []
    for path in sorted({r.path for r in routes}):
        module = modules.module(path).root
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
            if handler.type in {"identifier", "member_expression"}:
                title = py_text(handler)
                hit = modules.resolve(path, title)
                if not hit:
                    continue
                location, _, handler = hit
            elif handler.type not in {"arrow_function", "function_expression"}:
                continue
            steps = [Step(location, handler.start_point.row + 1, title)]
            seen = {(location, handler.start_byte)}
            queue = [(location, handler, 0, 0)]
            while queue and len(steps) < MAX_STEPS:
                source, fn, caller, depth = queue.pop(0)
                if depth + 1 >= MAX_DEPTH:
                    continue
                nodes = body_nodes(fn)
                blocked = shadowed(fn, nodes)
                for child in nodes:
                    if child.type != "call_expression":
                        continue
                    name = py_text(child.child_by_field_name("function"))
                    if name.split(".")[0] in blocked:
                        continue
                    resolved = modules.resolve(source, name)
                    if not resolved:
                        continue
                    target, symbol, definition = resolved
                    key = (target, definition.start_byte)
                    if key in seen:
                        continue
                    seen.add(key)
                    steps.append(
                        Step(target, definition.start_point.row + 1, symbol, caller=caller)
                    )
                    queue.append((target, definition, len(steps) - 1, depth + 1))
                    if len(steps) >= MAX_STEPS:
                        break
            flows.append(Flow(matching[0], tuple(steps), ()))
    return flows
