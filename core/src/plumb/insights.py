"""Bounded, source-linked examples of calls, early exits and calculations."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import tree_sitter_go
import tree_sitter_java
from tree_sitter import Language, Node, Parser

from plumb.entrypoints import py_text as text
from plumb.entrypoints import walk
from plumb.flow import Flow, PythonFiles
from plumb.imports import Edge
from plumb.inventory import Category, FileInfo
from plumb.jsimports import JsResolver
from plumb.jsmodules import Modules, body_nodes, shadowed
from plumb.language_usage import ECOSYSTEMS, extra_parsers
from plumb.model import FileEvidence
from plumb.usage import UsageIndex
from plumb.workspaces import Record

MAX_FILES = 350
MAX_BYTES = 5 * 1024 * 1024
MAX_FILE = 192 * 1024
MAX_PATHS = 10


@dataclass(frozen=True, order=True)
class Symbol:
    path: str
    line: int
    name: str

    def at(self, line: int | None = None) -> FileEvidence:
        return FileEvidence(
            path=self.path, start_line=line or self.line, end_line=line or self.line
        )


@dataclass(frozen=True, order=True)
class Link:
    caller: Symbol
    line: int
    target: Symbol


def paths(links: list[Link]) -> list[Record]:
    outgoing: dict[Symbol, list[Link]] = defaultdict(list)
    for link in sorted(set(links)):
        outgoing[link.caller].append(link)
    # Prefer a different starting file on each row. Never join on a bare function name.
    examples: list[list[Link]] = []
    for calls in outgoing.values():
        for first in calls[:4]:
            chain = [first]
            visited = {first.caller, first.target}
            while len(chain) < 3:
                child = next(
                    (
                        link
                        for link in outgoing.get(chain[-1].target, [])
                        if link.target not in visited
                    ),
                    None,
                )
                if not child:
                    break
                chain.append(child)
                visited.add(child.target)
            examples.append(chain)
    used: set[Link] = set()
    starts: set[str] = set()
    records: list[Record] = []
    for chain in sorted(examples, key=lambda x: -len(x)):
        if chain[0] in used or chain[0].caller.path in starts:
            continue
        starts.add(chain[0].caller.path)
        used.update(chain)
        refs: list[FileEvidence] = []
        names = [chain[0].caller.name]
        for call in chain:
            refs.extend([call.caller.at(call.line), call.target.at()])
            names.append(call.target.name)
        records.append((" → ".join(names) + ".", refs))
        if len(records) == MAX_PATHS:
            break
    return records


def _expression(node: Node | None) -> str:
    if node is None or node.end_byte - node.start_byte > 110:
        return ""
    expr = " ".join(text(node).split())
    if node.type == "parenthesized_expression":
        expr = expr[1:-1].strip()
    if not re.fullmatch(r"[a-zA-Z_!0-9][\w .!<>=+/*%&|-]*", expr) or re.search(
        r"\d{7}|//|/\*|\+\+|--|(?<![=!<>])=(?!=)", expr
    ):
        return ""
    return expr


def _outcome(node: Node) -> str:
    if node.type in {"throw_statement", "raise_statement"}:
        value = node.named_children[0] if node.named_children else None
        match = re.match(r"(?:new\s+)?([\w.]+)", text(value)[:100])
        return "raises " + match[1] if match else ""
    if node.type == "return_statement":
        if not node.named_children:
            return "returns early"
        result = _expression(node.named_children[0])
        if (
            result
            and re.fullmatch(r"(?:[a-zA-Z_]\w*(?:\.\w+)*|-?\d+(?:\.\d+)?)", result)
            and len(node.named_children) == 1
        ):
            return "returns " + result
    return ""


def _rule(symbol: Symbol, node: Node) -> tuple[int, Record] | None:
    """Only a direct first statement of the branch establishes the outcome."""
    if node.type == "if_statement":
        cond = _expression(node.child_by_field_name("condition"))
        action = node.child_by_field_name("consequence")
        if not cond or not action or node.child_by_field_name("initializer"):
            return None
        while action.type in {"block", "statement_list"}:
            first = next((c for c in action.named_children if c.type != "comment"), None)
            if first is None:
                return None
            action = first
        outcome = _outcome(action)
        if not outcome:
            return None
        words = {
            "==": "equals",
            "===": "strictly equals",
            "!=": "does not equal",
            "!==": "does not strictly equal",
            "<": "is below",
            "<=": "is at most",
            ">": "is above",
            ">=": "is at least",
        }
        match = re.fullmatch(r"([\w.]+)\s*(==?=|!==?|<=?|>=?)\s*(-?[\w.]+)", cond)
        if match:
            cond = f"{match[1]} {words[match[2]]} {match[3]}"
        elif re.fullmatch(r"![a-zA-Z_][\w.]*", cond):
            cond = cond[1:] + " is falsy"
        message = f"In {symbol.name}, if {cond}, the code {outcome}."
        rank = (
            0 if match and not re.search(r"\b(?:err|error|null|nil|None|undefined)\b", cond) else 2
        )
    elif node.type == "return_statement" and len(node.named_children) == 1:
        formula = _expression(node.named_children[0])
        if not re.fullmatch(r"[\w.]+(?:\s*[+*/%-]\s*[\w.]+){1,5}", formula):
            return None
        if not re.search(r"[A-Za-z_]", formula):
            return None
        action = node
        message = f"{symbol.name} returns the result of {formula}."
        rank = 1
    else:
        return None
    line = node.start_point.row + 1
    if action.end_point.row + 1 - line > 12:
        return None
    evidence = FileEvidence(path=symbol.path, start_line=line, end_line=action.end_point.row + 1)
    return rank, (message, [symbol.at(), evidence])


def _python_targets(py: PythonFiles, path: str) -> dict[str, tuple[str, str]]:
    bindings = py.bindings(path)
    found: dict[str, tuple[str, str]] = {}
    for name, binding in bindings.items():
        if binding.path in py.paths:
            found[name] = (binding.path, binding.name or "")
    return found


def examples(
    repo: Path,
    files: list[FileInfo],
    resolver: JsResolver,
    flows: list[Flow],
    edges: list[Edge],
    go_targets: dict[tuple[str, int, str], str] | None = None,
    usage: UsageIndex | None = None,
) -> tuple[list[Record], list[Record]]:
    """One analysis-local index. The byte and file budgets limit additional parsing."""
    supported = {"javascript", "typescript", "python", "java", "go"}
    enabled: set[str] = set()
    if usage and usage.enabled:
        enabled = usage.languages
        supported.update(enabled)
    sources = [
        f
        for f in files
        if f.category == Category.SOURCE
        and f.language in supported
        and 0 < f.size <= MAX_FILE
        and not f.path.endswith((".d.ts", ".min.js"))
        and not (f.language == "javascript" and f.size > max(4096, f.lines * 500))
    ]
    js = Modules(
        repo, {f.path for f in sources if f.language in {"javascript", "typescript"}}, resolver
    )
    py = PythonFiles(repo, [f.path for f in sources if f.path.endswith(".py")])
    parsers = {
        "go": Parser(Language(tree_sitter_go.language())),
        "java": Parser(Language(tree_sitter_java.language())),
    }
    if enabled - {"java"}:
        parsers.update(extra_parsers())
    focus = {step.path for flow in flows for step in flow.steps}
    targets = {e.target for e in edges}
    # Each Go edge is already resolved to a unique qualified package function.
    go_targets = go_targets or {}
    definitions: dict[tuple[str, str], Symbol] = {}
    go_calls: list[tuple[Symbol, int, str, str]] = []
    links: list[Link] = []
    rules: list[tuple[int, Record]] = []

    def priority(f: FileInfo) -> tuple[bool, bool, bool, int, str]:
        aux = bool(
            set(PurePosixPath(f.path).parts)
            & {"scripts", "tools", "benchmarks", "fixtures", ".github", "demo", "demos"}
        )
        return f.path not in focus, aux, f.path not in targets, f.path.count("/"), f.path

    remaining = MAX_BYTES
    for info in sorted(sources, key=priority)[:MAX_FILES]:
        if info.size > remaining:
            continue
        remaining -= info.size
        path = info.path
        language = info.language or ""
        bindings: dict[str, tuple[str, str]] = {}
        functions: list[tuple[str, Node]] = []
        if language in {"javascript", "typescript"}:
            module = js.module(path)
            root = module.root
            functions = list(module.functions.items())
            functions.extend(
                (text(n.child_by_field_name("name")), n)
                for n in walk(module.root)
                if n.type == "method_definition"
            )
        else:
            if language == "python":
                if path not in py.paths:
                    continue
                root = py.tree(path)
                bindings = _python_targets(py, path)
            else:
                root = parsers[language].parse((repo / path).read_bytes()).root_node
            if language in ECOSYSTEMS and language != "java" and usage:
                usage.scan(info, root, resolver)
                continue
            for fn in walk(root):
                if fn.type in {"function_definition", "function_declaration", "method_declaration"}:
                    functions.append((text(fn.child_by_field_name("name")), fn))
        if usage and usage.enabled:
            usage.scan(info, root, resolver)
        for name, fn in functions:
            if not name.isidentifier() or fn.has_error:
                continue
            caller = Symbol(path, fn.start_point.row + 1, name)
            if language == "go" and fn.type == "function_declaration":
                definitions[path, name] = caller
            nodes = body_nodes(fn)
            blocked = shadowed(fn, nodes)
            for node in nodes:
                if node.type in {"if_statement", "return_statement"}:
                    rule = _rule(caller, node)
                    if rule:
                        rules.append(rule)
                if node.type not in {"call_expression", "call"}:
                    continue
                callee = text(node.child_by_field_name("function"))
                base, _, method = callee.partition(".")
                if base in blocked:
                    continue
                line = node.start_point.row + 1
                if language in {"javascript", "typescript"}:
                    resolved = js.resolve(path, callee)
                    if resolved and resolved[0] != path:
                        other, symbol, definition = resolved
                        links.append(
                            Link(
                                caller, line, Symbol(other, definition.start_point.row + 1, symbol)
                            )
                        )
                elif language == "python" and base in bindings:
                    other, imported = bindings[base]
                    if bool(method) == bool(imported) or other == path:
                        continue
                    symbol = method or imported
                    if symbol.isidentifier() and (definition := py.function(other, symbol)):
                        links.append(
                            Link(
                                caller, line, Symbol(other, definition.start_point.row + 1, symbol)
                            )
                        )
                elif (
                    language == "go" and method and (target := go_targets.get((path, line, callee)))
                ):
                    go_calls.append((caller, line, target, method))
    for caller, line, other, symbol in go_calls:
        if (other, symbol) in definitions:
            links.append(Link(caller, line, definitions[other, symbol]))
    if usage and usage.enabled:
        usage.connect(links)
    chosen: list[Record] = []
    used: set[str] = set()
    for _, record in sorted(rules, key=lambda r: r[0]):
        if record[1][0].path in used:
            continue
        used.add(record[1][0].path)
        chosen.append(record)
        if len(chosen) == 10:
            break
    return paths(links), chosen
