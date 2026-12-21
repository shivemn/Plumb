"""Resolve direct ES and CommonJS calls, stopping at ambiguous or dynamic targets."""

from __future__ import annotations

import re
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

from tree_sitter import Node

from plumb.entrypoints import py_text as text
from plumb.entrypoints import walk
from plumb.jsimports import JsResolver, js_parser_for

FUNCTIONS = {
    "function_declaration",
    "function_expression",
    "arrow_function",
    "method_definition",
    "generator_function_declaration",
    "generator_function",
}


def body_nodes(node: Node) -> list[Node]:
    """Only the current function body, never a callback or unused nested function."""
    body = node.child_by_field_name("body")
    stack = [body] if body else []
    found: list[Node] = []
    while stack:
        child = stack.pop()
        if child.type in FUNCTIONS | {
            "function_definition",
            "lambda",
            "class_definition",
            "class_declaration",
            "func_literal",
            "lambda_expression",
        }:
            continue
        found.append(child)
        stack.extend(reversed(child.named_children))
    return found


def shadowed(node: Node, body: list[Node]) -> set[str]:
    params = node.child_by_field_name("parameters") or node.child_by_field_name("parameter")
    blocked = set(re.findall(r"[\w$]+", text(params)))
    for child in body:
        if child.type in {
            "variable_declarator",
            "assignment_expression",
            "assignment",
            "augmented_assignment",
            "for_statement",
            "for_in_statement",
        }:
            left = child.child_by_field_name("name") or child.child_by_field_name("left")
            blocked.update(re.findall(r"[\w$]+", text(left)))
    return blocked


@dataclass
class Module:
    root: Node
    functions: dict[str, Node] = field(default_factory=dict[str, Node])
    imports: dict[str, tuple[str, str]] = field(default_factory=dict[str, tuple[str, str]])
    exports: dict[str, str] = field(default_factory=dict[str, str])
    forwards: dict[str, tuple[str, str]] = field(default_factory=dict[str, tuple[str, str]])


class Modules:
    def __init__(self, repo: Path, paths: set[str], resolver: JsResolver):
        self.repo = repo
        self.paths = paths
        self.resolver = resolver
        self.cache: OrderedDict[str, Module] = OrderedDict()

    def module(self, path: str) -> Module:
        if path in self.cache:
            self.cache.move_to_end(path)
            return self.cache[path]
        root = js_parser_for(path).parse((self.repo / path).read_bytes()).root_node
        mod = Module(root)
        for statement in root.named_children:
            spec = text(statement.child_by_field_name("source")).strip("'\"")
            target = self.resolver.resolve(path, spec) if spec else None
            if target not in self.paths:
                target = None
            if (
                statement.type == "import_statement"
                and target
                and not text(statement).startswith("import type ")
            ):
                for item in walk(statement):
                    if item.type == "import_specifier" and not text(item).startswith("type "):
                        name = text(item.child_by_field_name("name"))
                        alias = text(item.child_by_field_name("alias")) or name
                        mod.imports[alias] = (target, name)
                    elif item.type == "identifier" and item.parent:
                        if item.parent.type == "import_clause":
                            mod.imports[text(item)] = (target, "default")
                        elif item.parent.type == "namespace_import":
                            mod.imports[text(item)] = (target, "*")
            exported = statement.type == "export_statement"
            default = exported and any(c.type == "default" for c in statement.children)
            if exported:
                for clause in statement.named_children:
                    if clause.type != "export_clause":
                        continue
                    for item in clause.named_children:
                        name = text(item.child_by_field_name("name"))
                        alias = text(item.child_by_field_name("alias")) or name
                        if target:
                            mod.forwards[alias] = (target, name)
                        elif not spec and name:
                            mod.exports[alias] = name
                value = statement.child_by_field_name("value")
                if default and value:
                    if value.type == "identifier":
                        mod.exports["default"] = text(value)
                    elif value.type in FUNCTIONS:
                        mod.functions["default"] = value
                        mod.exports["default"] = "default"
            node = statement.child_by_field_name("declaration") if exported else statement
            if node is None:
                continue
            if node.type == "function_declaration":
                name = text(node.child_by_field_name("name"))
                mod.functions[name] = node
                if exported:
                    mod.exports["default" if default else name] = name
            elif node.type in {"lexical_declaration", "variable_declaration"}:
                for decl in node.named_children:
                    name = text(decl.child_by_field_name("name"))
                    value = decl.child_by_field_name("value")
                    if value and value.type in FUNCTIONS and name.isidentifier():
                        mod.functions[name] = value
                        if exported:
                            mod.exports[name] = name
                    elif value and value.type == "call_expression":
                        match = re.fullmatch(r"""require\(\s*['"]([^'"]+)['"]\s*\)""", text(value))
                        if not match:
                            continue
                        required = self.resolver.resolve(path, match[1])
                        if required and required in self.paths:
                            if name.isidentifier():
                                mod.imports[name] = (required, "require")
                            elif name.startswith("{") and name.endswith("}"):
                                for pair in name[1:-1].split(","):
                                    key, _, local = pair.partition(":")
                                    if key.strip().isidentifier():
                                        mod.imports[(local or key).strip()] = (
                                            required,
                                            key.strip(),
                                        )
            elif node.type == "expression_statement" and node.named_children:
                expr = node.named_children[0]
                if expr.type != "assignment_expression":
                    continue
                lhs = text(expr.child_by_field_name("left"))
                value = expr.child_by_field_name("right")
                key = (
                    lhs.split(".")[-1]
                    if re.fullmatch(r"(?:module\.)?exports\.\w+", lhs)
                    else "default"
                    if lhs == "module.exports"
                    else ""
                )
                if not key or not value:
                    continue
                if value.type == "identifier":
                    mod.exports[key] = text(value)
                elif value.type in FUNCTIONS:
                    mod.functions["@" + key] = value
                    mod.exports[key] = "@" + key
                elif key == "default" and value.type == "object":
                    for prop in value.named_children:
                        if prop.type == "shorthand_property_identifier":
                            mod.exports[text(prop)] = text(prop)
                        elif prop.type == "pair":
                            member = prop.child_by_field_name("value")
                            if member and member.type == "identifier":
                                mod.exports[text(prop.child_by_field_name("key"))] = text(member)
        self.cache[path] = mod
        if len(self.cache) > 32:
            self.cache.popitem(last=False)
        return mod

    def resolve(self, path: str, callee: str) -> tuple[str, str, Node] | None:
        mod = self.module(path)
        if callee in mod.functions:
            return path, callee, mod.functions[callee]
        base, _, method = callee.partition(".")
        binding = mod.imports.get(base)
        if not binding:
            return None
        source, name = binding
        if method:
            if name not in ("*", "require"):
                return None
            name = method
        elif name == "require":
            name = "default"
        for _ in range(5):
            target = self.module(source)
            if name in target.forwards:
                source, name = target.forwards[name]
                continue
            local = target.exports.get(name)
            if not local:
                break
            if local in target.functions:
                definition = target.functions[local]
                declared = text(definition.child_by_field_name("name"))
                return source, declared or local.removeprefix("@"), definition
            if local not in target.imports:
                break
            source, name = target.imports[local]
        return None
