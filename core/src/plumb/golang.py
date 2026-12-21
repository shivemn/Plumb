"""Static Go support for module-local qualified calls and executable mains."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path, PurePosixPath

import tree_sitter_go
from tree_sitter import Language, Parser

from plumb.entrypoints import EntryKind, EntryPoint, py_text, walk
from plumb.imports import Edge
from plumb.inventory import Category, FileInfo
from plumb.publicapi import NameKind, PublicApi, PublicName, summary_line


def analyze_go(
    repo: Path, files: list[FileInfo], targets: dict[tuple[str, int, str], str] | None = None
) -> tuple[list[Edge], list[EntryPoint]]:
    sources = [
        f for f in files if f.language == "go" and f.category in (Category.SOURCE, Category.TEST)
    ]
    if not sources:
        return [], []
    parser = Parser(Language(tree_sitter_go.language()))
    modules: dict[str, str] = {}
    for f in files:
        if PurePosixPath(f.path).name != "go.mod" or f.category != Category.CONFIG:
            continue
        match = re.search(
            r"(?m)^module\s+([^\s]+)", (repo / f.path).read_text(encoding="utf-8", errors="replace")
        )
        if match:
            modules[str(PurePosixPath(f.path).parent)] = match[1].strip('"')
    packages: dict[str, str] = {}
    definitions: dict[tuple[str, str], list[str]] = defaultdict(list)
    references: list[tuple[str, int, str, str]] = []
    imports_by_file: dict[str, tuple[dict[str, str], list[str]]] = {}
    mains: list[EntryPoint] = []
    for f in sources:
        path = PurePosixPath(f.path)
        base = next((folder for folder in path.parents if str(folder) in modules), None)
        package = ""
        if base is not None:
            package = str(PurePosixPath(modules[str(base)]) / path.parent.relative_to(base))
        root = parser.parse((repo / path).read_bytes()).root_node
        imports: dict[str, str] = {}
        unnamed: list[str] = []
        imports_by_file[f.path] = (imports, unnamed)
        name = ""
        for node in walk(root):
            if node.type == "package_clause" and node.named_children:
                name = py_text(node.named_children[0])
                if package and f.category == Category.SOURCE:
                    packages[package] = name
            elif node.type == "import_spec":
                target = py_text(node.child_by_field_name("path")).strip('"\x60')
                alias = py_text(node.child_by_field_name("name"))
                if alias:
                    imports[alias] = target
                else:
                    unnamed.append(target)
            elif node.type == "function_declaration":
                symbol = py_text(node.child_by_field_name("name"))
                if f.category == Category.SOURCE:
                    if symbol == "main" and name == "main":
                        mains.append(
                            EntryPoint(
                                EntryKind.MAIN, "main", f.path, node.start_point.row + 1, "go"
                            )
                        )
                    if package and symbol[:1].isupper():
                        definitions[package, symbol].append(f.path)
            elif node.type == "selector_expression":
                owner = py_text(node.child_by_field_name("operand"))
                symbol = py_text(node.child_by_field_name("field"))
                if owner.isidentifier() and symbol[:1].isupper():
                    references.append((f.path, node.start_point.row + 1, owner, symbol))
    for imports, unnamed in imports_by_file.values():
        for target in unnamed:
            if target in packages:
                imports[packages[target]] = target
    edges: list[Edge] = []
    seen: set[tuple[str, str]] = set()
    for source, line, alias, symbol in references:
        target = imports_by_file[source][0].get(alias)
        if not target:
            continue
        candidates = definitions.get((target, symbol), [])
        if len(candidates) == 1 and targets is not None:
            targets[source, line, alias + "." + symbol] = candidates[0]
        if len(candidates) == 1 and (source, candidates[0]) not in seen:
            edges.append(Edge(source, candidates[0], line))
            seen.add((source, candidates[0]))
    return edges, mains


def go_api(repo: Path, files: list[FileInfo]) -> PublicApi | None:
    """Exported top-level functions of the module's root package, without running Go."""
    if not any(f.path == "go.mod" for f in files):
        return None
    parser = Parser(Language(tree_sitter_go.language()))
    names: dict[str, PublicName] = {}
    package = ""
    for f in files:
        if f.language != "go" or f.category != Category.SOURCE or "/" in f.path:
            continue
        root = parser.parse((repo / f.path).read_bytes()).root_node
        clause = next((n for n in root.named_children if n.type == "package_clause"), None)
        if not clause or not clause.named_children:
            continue
        current = py_text(clause.named_children[0])
        if current == "main":
            continue
        if package and current != package:
            return None
        package = current
        for node in root.named_children:
            if node.type != "function_declaration":
                continue
            symbol = py_text(node.child_by_field_name("name"))
            if not symbol[:1].isupper():
                continue
            comments: list[str] = []
            prev = node.prev_named_sibling
            row = node.start_point.row
            while prev and prev.type == "comment" and prev.end_point.row == row - 1:
                comments.append(py_text(prev))
                row = prev.start_point.row
                prev = prev.prev_named_sibling
            doc = summary_line("\n".join(reversed(comments)))
            params = py_text(node.child_by_field_name("parameters"))
            signature = " ".join(params[1:-1].split())
            names.setdefault(
                symbol,
                PublicName(
                    symbol,
                    NameKind.FUNCTION,
                    f.path,
                    node.start_point.row + 1,
                    signature if len(signature) <= 120 else "...",
                    doc,
                ),
            )
    ordered = sorted(
        names.values(), key=lambda n: (not n.summary, not n.name.startswith("New"), n.name)
    )
    return PublicApi(package, "go.mod", ordered) if ordered else None
