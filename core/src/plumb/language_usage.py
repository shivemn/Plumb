"""Resolve common package bindings from syntax, without loading a project's code."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath

import tree_sitter_c_sharp
import tree_sitter_php
import tree_sitter_ruby
import tree_sitter_rust
from tree_sitter import Language, Node, Parser

from plumb.entrypoints import py_text as text
from plumb.entrypoints import walk
from plumb.model import Ecosystem, PackagePin

type Key = tuple[Ecosystem, str, str]
ECOSYSTEMS: dict[str, Ecosystem] = {
    "java": "Maven",
    "csharp": "NuGet",
    "php": "Packagist",
    "ruby": "RubyGems",
    "rust": "crates.io",
}


def extra_parsers() -> dict[str, Parser]:
    return {
        "rust": Parser(Language(tree_sitter_rust.language())),
        "csharp": Parser(Language(tree_sitter_c_sharp.language())),
        "php": Parser(Language(tree_sitter_php.language_php())),
        "ruby": Parser(Language(tree_sitter_ruby.language())),
    }


# Coordinates need not be namespace prefixes. Do not map a whole vendor to all its artifacts.
JAVA = {
    "com.fasterxml.jackson.core:jackson-databind": "com.fasterxml.jackson.databind",
    "com.fasterxml.jackson.core:jackson-core": "com.fasterxml.jackson.core",
    "com.google.code.gson:gson": "com.google.gson",
    "com.google.guava:guava": "com.google.common",
    "org.yaml:snakeyaml": "org.yaml.snakeyaml",
    "org.apache.logging.log4j:log4j-core": "org.apache.logging.log4j.core",
    "org.apache.logging.log4j:log4j-api": "org.apache.logging.log4j",
    "commons-io:commons-io": "org.apache.commons.io",
    "org.slf4j:slf4j-api": "org.slf4j",
}
SCOPES = {
    "function_definition",
    "method_declaration",
    "constructor_declaration",
    "method",
    "singleton_method",
    "function_item",
    "lambda_expression",
    "closure_expression",
    "anonymous_function",
    "arrow_function",
    "local_function_statement",
}
CALLS = {
    "method_invocation",
    "invocation_expression",
    "object_creation_expression",
    "scoped_call_expression",
    "member_call_expression",
    "function_call_expression",
    "call_expression",
    "call",
}
PATH = re.compile(r"[$\w-]+(?:[.][$\w-]+)*")


@dataclass(frozen=True)
class Binding:
    group: Key
    line: int
    local: str
    target: str
    qualified: bool = False


def _flatten(value: str) -> str:
    return value.strip("\\").replace("::", ".").replace("\\", ".").replace("->", ".")


def _prefixes(pin: PackagePin) -> list[str]:
    name = pin.name
    if pin.ecosystem == "Maven":
        if name in JAVA:
            return [JAVA[name]]
        group, _, artifact = name.partition(":")
        leaf = artifact.replace("-", ".")
        if group.endswith("." + leaf) or group == leaf:
            return [group]
        return [group + "." + leaf, group + "." + artifact.replace("-", "")]
    if pin.ecosystem == "Packagist":
        return [_flatten(s) for s in pin.namespaces] or [name.replace("/", ".").replace("-", "")]
    if pin.ecosystem == "crates.io":
        return [name.replace("-", "_")]
    return [name]


class Namespaces:
    def __init__(self, groups: dict[Key, list[PackagePin]]):
        self.lookup: dict[Key, set[Key]] = defaultdict(set)
        for key, pins in groups.items():
            eco, _, folder = key
            if eco in ECOSYSTEMS.values():
                for pin in pins:
                    for prefix in _prefixes(pin):
                        if prefix:
                            self.lookup[eco, prefix.lower(), folder].add(key)

    def resolve(self, path: str, language: str, full: str) -> Key | None:
        eco = ECOSYSTEMS[language]
        parents = PurePosixPath(path).parents
        candidate = full.lower()
        while candidate:
            for folder in parents:
                keys = self.lookup.get((eco, candidate, str(folder)))
                if keys:
                    return next(iter(keys)) if len(keys) == 1 else None
            candidate = candidate.rpartition(".")[0]
        return None


def _rust(node: Node | None, base: str = "", depth: int = 0) -> Iterator[tuple[str, str]]:
    if not node or depth > 12:
        return
    if node.type == "scoped_use_list":
        prefix = base + _flatten(text(node.child_by_field_name("path"))) + "."
        yield from _rust(node.child_by_field_name("list"), prefix, depth + 1)
    elif node.type == "use_list":
        for child in node.named_children:
            yield from _rust(child, base, depth + 1)
    else:
        full = base + _flatten(text(node.child_by_field_name("path") or node))
        full = full.removesuffix(".self")
        yield full, text(node.child_by_field_name("alias")) or full.split(".")[-1]


def _imports(node: Node, lang: str) -> Iterator[tuple[str, str]]:
    if node.has_error:
        return
    if lang == "rust" and node.type == "use_declaration":
        yield from _rust(node.child_by_field_name("argument"))
    elif lang == "java" and node.type == "import_declaration":
        if not node.named_children:
            return
        name = text(node.named_children[0])
        yield (
            name,
            "*" if any(c.type == "asterisk" for c in node.named_children) else name.split(".")[-1],
        )
    elif lang == "csharp" and node.type == "using_directive":
        if node.named_children:
            alias = text(node.child_by_field_name("name"))
            yield text(node.named_children[-1]), alias or ("!" if "static " in text(node) else "*")
    elif lang == "php" and node.type == "namespace_use_declaration":
        for child in node.named_children:
            if child.type == "namespace_use_clause" and child.named_children:
                full = _flatten(text(child.named_children[0]))
                yield full, text(child.child_by_field_name("alias")) or full.split(".")[-1]
    elif (
        lang == "ruby"
        and node.type == "call"
        and text(node.child_by_field_name("method")) == "require"
    ):
        match = re.fullmatch(r"""require\s*\(?\s*['"]([\w-]+)(?:/[\w/-]+)?['"]\s*\)?""", text(node))
        if match:
            yield match[1], match[1].replace("_", "").replace("-", "")


def _field(node: Node, key: str) -> str:
    return text(node.child_by_field_name(key))


def _callee(node: Node) -> str:
    if node.type == "object_creation_expression":
        cls = _field(node, "type") or (text(node.named_children[0]) if node.named_children else "")
        return _flatten(cls) + ".new"
    if node.type in {"call_expression", "invocation_expression", "function_call_expression"}:
        fn = node.child_by_field_name("function")
        if fn and fn.type == "generic_function":
            fn = fn.child_by_field_name("function")
        return _flatten(text(fn))
    receiver = _field(node, "receiver") or _field(node, "object") or _field(node, "scope")
    name = _field(node, "method") or _field(node, "name")
    return _flatten(receiver + "." + name if receiver else name)


def _scope(node: Node) -> Node | None:
    parent = node.parent
    while parent:
        if parent.type in SCOPES:
            return parent
        parent = parent.parent
    return None


def _instance(node: Node) -> tuple[str, str]:
    if node.type == "variable_declarator":
        name = _field(node, "name")
        value = node.child_by_field_name("value")
        if not value and node.named_children:
            value = node.named_children[-1]
    elif node.type == "let_declaration":
        name = _field(node, "pattern")
        value = node.child_by_field_name("value")
    else:
        name = _field(node, "left")
        value = node.child_by_field_name("right")
    cls = ""
    if value and value.type in CALLS:
        raw = _callee(value)
        if raw.endswith(".new"):
            cls = raw[:-4]
    return name, cls


@dataclass(frozen=True)
class Call:
    node: Node
    scope: Node | None
    name: str
    binding: Binding | None
    symbol: str


def trace(
    root: Node, path: str, lang: str, registry: Namespaces
) -> tuple[list[Binding], list[Call]]:
    imports: list[Binding] = []
    calls: list[Call] = []
    aliases: dict[str, Binding | None] = {}
    wildcards: list[Binding] = []
    local: set[str] = set()
    # A namespace import alone cannot attribute unrelated framework calls.
    framework = {
        "Console",
        "Math",
        "String",
        "File",
        "Path",
        "System",
        "DateTime",
        "Guid",
        "Task",
        "Convert",
        "Environment",
        "Object",
        "Arrays",
        "Collections",
        "List",
    }
    instances: dict[tuple[int, str], tuple[str, int]] = {}
    pending: list[Node] = []
    for node in walk(root):
        if node.type in {
            "class_declaration",
            "class",
            "struct_item",
            "mod_item",
            "struct_declaration",
            "function_item",
            "function_definition",
            "method_declaration",
        }:
            local.add(_field(node, "name"))
        if node.type in {
            "variable_declarator",
            "let_declaration",
            "assignment",
            "assignment_expression",
            "parameter",
            "formal_parameter",
            "simple_parameter",
        }:
            scope = _scope(node)
            name, cls = _instance(node)
            name = name or _field(node, "name") or _field(node, "pattern")
            key = (scope.id if scope else 0, name)
            if name:
                instances[key] = (cls if key not in instances else "", node.end_byte)
        if node.type in CALLS and not node.has_error:
            pending.append(node)
        if node.type not in {
            "use_declaration",
            "import_declaration",
            "using_directive",
            "namespace_use_declaration",
            "call",
        } or _scope(node):
            continue
        for full, alias in _imports(node, lang):
            if len(full) > 240 or not PATH.fullmatch(full):
                continue
            group = registry.resolve(path, lang, full)
            if not group:
                if alias not in {"*", "!"}:
                    aliases[alias] = None
                continue
            b = Binding(group, node.start_point.row + 1, alias, full)
            imports.append(b)
            if alias in {"*", "!"}:
                wildcards.append(b)
            else:
                aliases[alias] = b if alias not in aliases else None

    for node in pending:
        name = _callee(node)
        if len(name) > 200 or not PATH.fullmatch(name):
            continue
        scope = _scope(node)
        head, sep, rest = name.partition(".")
        if head in local:
            if not sep:
                calls.append(Call(node, scope, name, None, ""))
            continue
        receiver = instances.get((scope.id if scope else 0, head))
        resolved = name
        if receiver:
            cls, pos = receiver
            if not cls or cls.partition(".")[0] in local or node.start_byte < pos or not sep:
                continue
            resolved = cls + "." + rest
            head, sep, rest = resolved.partition(".")
        alias = head.lower() if lang == "ruby" else head
        b = aliases.get(alias)
        symbol = resolved
        if b:
            if lang == "ruby":
                if not sep or not head[0].isupper() or node.start_point.row + 1 < b.line:
                    continue
            else:
                symbol = b.target + sep + rest
        elif alias in aliases:
            continue
        elif lang != "ruby" and sep and (group := registry.resolve(path, lang, resolved)):
            b = Binding(group, node.start_point.row + 1, head, head, True)
        elif len(wildcards) == 1 and head not in framework:
            candidate = wildcards[0]
            if candidate.local == "*" and (not sep or not head[0].isupper()):
                continue
            if candidate.local == "!" and sep:
                continue
            b = candidate
            symbol = b.target + "." + resolved
        if b:
            calls.append(Call(node, scope, name, b, symbol))
    return imports, calls
