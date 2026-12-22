"""Static dependency maintenance evidence, collected independently of advisory data."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from tree_sitter import Node

from plumb.deps import Dependency
from plumb.entrypoints import py_text as text
from plumb.entrypoints import walk
from plumb.imports import Edge, python_tree_imports
from plumb.inventory import Category, FileInfo
from plumb.jsimports import JsResolver
from plumb.jsmodules import FUNCTIONS, body_nodes, shadowed
from plumb.language_usage import ECOSYSTEMS, Binding, Key, Namespaces, trace
from plumb.model import (
    Ecosystem,
    PackageInventory,
    PackagePin,
    PackageTrace,
    Place,
    UsageSite,
    UsageStep,
)

if TYPE_CHECKING:
    from plumb.insights import Link

type Function = tuple[str, int, str]
MAX_SITES = 600
MAX_PER_GROUP = 12
LANGUAGES = {"python", "go", "javascript", "typescript"}
SCOPES = FUNCTIONS | {"function_definition", "func_literal", "lambda"}
PY_MODULES = {
    "yaml": "pyyaml",
    "PIL": "pillow",
    "sklearn": "scikit-learn",
    "bs4": "beautifulsoup4",
    "dotenv": "python-dotenv",
    "dateutil": "python-dateutil",
    "cv2": "opencv-python",
    "Crypto": "pycryptodome",
    "jwt": "pyjwt",
    "attr": "attrs",
    "googleapiclient": "google-api-python-client",
}


def _js_names(node: Node) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    for item in walk(node):
        if item.type == "import_specifier" and not re.match(r"type\s", text(item)):
            name = text(item.child_by_field_name("name"))
            result.append((text(item.child_by_field_name("alias")) or name, name))
        if (
            item.type == "identifier"
            and item.parent
            and item.parent.type in {"namespace_import", "import_clause"}
        ):
            result.append((text(item), ""))
    return result


def _local_names(node: Node | None) -> list[tuple[str, str]]:
    if not node:
        return []
    if node.type == "identifier":
        return [(text(node), "")]
    if node.type != "object_pattern":
        return []
    names: list[tuple[str, str]] = []
    for child in node.named_children:
        if child.type == "shorthand_property_identifier_pattern":
            names.append((text(child), text(child)))
        elif child.type == "pair_pattern":
            names.append(
                (text(child.child_by_field_name("value")), text(child.child_by_field_name("key")))
            )
    return names


def _scope(call: Node) -> Node | None:
    parent = call.parent
    while parent:
        if parent.type in SCOPES:
            return parent
        parent = parent.parent
    return None


def _symbol(fn: Node) -> str:
    name = text(fn.child_by_field_name("name"))
    if not name and fn.parent and fn.parent.type == "variable_declarator":
        name = text(fn.parent.child_by_field_name("name"))
    return name if name.isidentifier() else "(callback)"


class UsageIndex:
    """Use the nearest pin group, and retain uncertainty when several releases coexist."""

    def __init__(
        self,
        inventory: PackageInventory,
        deps: list[Dependency],
        files: list[FileInfo],
        edges: list[Edge],
    ):
        self.inventory = inventory
        self.enabled = bool(inventory.pins)
        self.groups: dict[Key, list[PackagePin]] = defaultdict(list)
        for pin in inventory.pins:
            self.groups[pin.ecosystem, pin.name, str(PurePosixPath(pin.path).parent)].append(pin)
        self.registry = Namespaces(self.groups)
        ecosystems_present = {p.ecosystem for p in inventory.pins}
        self.languages = {lang for lang, eco in ECOSYSTEMS.items() if eco in ecosystems_present}
        self.declarations: dict[Key, Place] = {}
        ecosystems: dict[str, Ecosystem] = {"npm": "npm", "python": "PyPI", "maven": "Maven"}
        for dep in deps:
            ecosystem = ecosystems.get(dep.ecosystem)
            if ecosystem:
                key = self._nearest(dep.path, ecosystem, dep.name)
                if key and key[2] == str(PurePosixPath(dep.path).parent):
                    self.declarations.setdefault(key, Place(path=dep.path, line=dep.line))
        self.internal = {(e.source, e.line) for e in edges}
        self.sources = {
            f.path
            for f in files
            if f.language in LANGUAGES | self.languages and f.category == Category.SOURCE
        }
        self.scanned = 0
        self.sites: dict[Key, dict[tuple[str, int, str], UsageSite]] = defaultdict(dict)
        self.incoming: dict[Function, list[tuple[Function, int]]] = defaultdict(list)
        self.count = 0
        self.limited = False

    def _nearest(self, path: str, eco: Ecosystem, name: str) -> Key | None:
        for parent in PurePosixPath(path).parents:
            key = (eco, name, str(parent))
            if key in self.groups:
                return key
        return None

    def _python(self, path: str, root: Node) -> list[Binding]:
        result: list[Binding] = []
        for imp in python_tree_imports(root, top_level=True):
            if imp.level or not imp.module or (path, imp.line) in self.internal:
                continue
            module = imp.module.split(".")[0]
            primary = self._nearest(path, "PyPI", module.lower().replace("_", "-"))
            alternate = self._nearest(path, "PyPI", PY_MODULES.get(module, ""))
            if primary and alternate and primary != alternate:
                continue
            group = primary or alternate
            if not group:
                continue
            names = imp.local_names or imp.names or (module,)
            for i, local in enumerate(names):
                target = imp.module if imp.local_names else module
                if imp.names:
                    target = imp.module + "." + imp.names[i]
                if local.isidentifier():
                    result.append(Binding(group, imp.line, local, target))
        return result

    def _javascript(self, path: str, root: Node, resolver: JsResolver) -> list[Binding]:
        result: list[Binding] = []
        for statement in root.named_children:
            if statement.type == "import_statement":
                if re.match(r"import\s+type\s", text(statement)):
                    continue
                spec = text(statement.child_by_field_name("source")).strip("'\"")
                names = _js_names(statement)
                if not names and any(n.type == "import_clause" for n in statement.named_children):
                    continue
                self._add_js(result, path, statement, spec, names, resolver)
            elif statement.type in {
                "lexical_declaration",
                "variable_declaration",
                "expression_statement",
            }:
                for child in statement.named_children:
                    value = (
                        child.child_by_field_name("value")
                        if child.type == "variable_declarator"
                        else child
                    )
                    if value is None or value.type != "call_expression":
                        continue
                    match = re.fullmatch(r"""require\(\s*['"]([^'"]+)['"]\s*\)""", text(value))
                    if match:
                        names = _local_names(child.child_by_field_name("name"))
                        self._add_js(result, path, value, match[1], names, resolver)
        return result

    def _add_js(
        self,
        result: list[Binding],
        path: str,
        node: Node,
        spec: str,
        names: list[tuple[str, str]],
        resolver: JsResolver,
    ) -> None:
        if not spec or spec.startswith((".", "/", "node:", "#")) or resolver.resolve(path, spec):
            return
        package = "/".join(spec.split("/")[:2]) if spec.startswith("@") else spec.split("/")[0]
        group = self._nearest(path, "npm", package)
        if group:
            result.extend(
                Binding(
                    group, node.start_point.row + 1, name, spec + ("." + symbol if symbol else "")
                )
                for name, symbol in (names or [("", "")])
            )

    def _go(self, path: str, root: Node) -> list[Binding]:
        result: list[Binding] = []
        for child in root.named_children:
            if child.type != "import_declaration":
                continue
            for item in walk(child):
                if item.type != "import_spec":
                    continue
                spec = text(item.child_by_field_name("path")).strip('"\x60')
                local = (
                    text(item.child_by_field_name("name"))
                    or re.sub(r"/v\d+$", "", spec).split("/")[-1]
                )
                module = spec
                while module:
                    group = self._nearest(path, "Go", module)
                    if group:
                        result.append(
                            Binding(
                                group,
                                item.start_point.row + 1,
                                local if local not in {"_", "."} else "",
                                spec,
                            )
                        )
                        break
                    module = module.rpartition("/")[0]
        return result

    def _record(
        self, b: Binding, path: str, steps: list[UsageStep], symbol: str | None = None
    ) -> None:
        sites = self.sites[b.group]
        # Keep one import-only row per file until calls give stronger evidence.
        if steps and (path, 0, "") in sites:
            del sites[path, 0, ""]
            self.count -= 1
        key = (path, steps[-1].line if steps else 0, symbol or "")
        if key in sites:
            return
        if self.count >= MAX_SITES or len(sites) >= MAX_PER_GROUP:
            self.limited = True
            return
        sites[key] = UsageSite(
            imported=Place(path=path, line=b.line),
            steps=steps,
            symbol=symbol,
            qualified=b.qualified,
            inferred=b.local in {"*", "!"},
        )
        self.count += 1

    def scan(self, info: FileInfo, root: Node, resolver: JsResolver) -> None:
        if info.language in self.languages:
            self.scanned += 1
            self._extra(info.path, info.language or "", root)
            return
        if info.language not in LANGUAGES:
            return
        self.scanned += 1
        path = info.path
        if info.language == "python":
            bindings = self._python(path, root)
        elif info.language == "go":
            bindings = self._go(path, root)
        else:
            bindings = self._javascript(path, root, resolver)
        aliases: dict[str, Binding | None] = {}
        for b in bindings:
            self._record(b, path, [])
            if b.local:
                aliases[b.local] = b if b.local not in aliases else None
        blocked: dict[int, set[str]] = {}
        local: dict[str, Function | None] = {}
        # File-level rebinding invalidates the imported name even inside a function.
        for statement in root.named_children:
            if statement.type in {"export_statement", "decorated_definition"}:
                statement = (
                    statement.child_by_field_name("declaration")
                    or statement.child_by_field_name("definition")
                    or statement
                )
            if statement.type in {
                "function_declaration",
                "function_definition",
                "class_definition",
                "class_declaration",
            }:
                symbol = text(statement.child_by_field_name("name"))
                aliases.pop(symbol, None)
                if statement.type in {"function_definition", "function_declaration"}:
                    local[symbol] = (
                        (path, statement.start_point.row + 1, symbol)
                        if symbol not in local
                        else None
                    )
            if statement.type == "expression_statement" and statement.named_children:
                expr = statement.named_children[0]
                if expr.type in {"assignment", "assignment_expression", "augmented_assignment"}:
                    assigned = text(expr.child_by_field_name("left"))
                    aliases.pop(assigned, None)
                    local[assigned] = None
        # Files that only call a wrapper can still contribute earlier steps.
        if not aliases and not local:
            return
        for node in walk(root):
            if node.type not in {"call", "call_expression", "new_expression"} or node.has_error:
                continue
            callee = text(
                node.child_by_field_name("function") or node.child_by_field_name("constructor")
            )
            if not re.fullmatch(r"[\w$]+(?:\.[\w$]+)*", callee) or len(callee) > 160:
                continue
            name = callee.partition(".")[0]
            bound = aliases.get(name)
            target = local.get(callee)
            if not bound and not target:
                continue
            line = node.start_point.row + 1
            frames: list[UsageStep] = []
            fn = _scope(node)
            if fn:
                outer: Node | None = fn
                while outer:
                    if outer.id not in blocked:
                        nodes = body_nodes(outer)
                        names = shadowed(outer, nodes)
                        for item in nodes:
                            if item.type in {
                                "short_var_declaration",
                                "var_spec",
                                "import_statement",
                                "import_from_statement",
                            }:
                                left = item.child_by_field_name("left") or item.child_by_field_name(
                                    "name"
                                )
                                names.update(re.findall(r"\w+", text(left or item)))
                        blocked[outer.id] = names
                    if name in blocked[outer.id]:
                        break
                    outer = _scope(outer)
                if outer:
                    continue
                frames.append(UsageStep(path=path, line=fn.start_point.row + 1, name=_symbol(fn)))
            if not bound:
                if target and fn and _symbol(fn) != "(callback)":
                    self.incoming[target].append(
                        ((path, fn.start_point.row + 1, _symbol(fn)), line)
                    )
                continue
            if not fn and info.language == "python" and line < bound.line:
                continue
            frames.append(UsageStep(path=path, line=line, name=callee))
            symbol = bound.target + callee[len(name) :]
            self._record(bound, path, frames, symbol)

    def _extra(self, path: str, language: str, root: Node) -> None:
        imports, calls = trace(root, path, language, self.registry)
        for b in imports:
            self._record(b, path, [])
        definitions: dict[str, Function | None] = {}
        for fn in walk(root):
            if fn.type in {"method_declaration", "function_definition", "method", "function_item"}:
                name = _symbol(fn)
                definitions[name] = (
                    (path, fn.start_point.row + 1, name) if name not in definitions else None
                )
        for call in calls:
            line = call.node.start_point.row + 1
            scope = call.scope
            steps: list[UsageStep] = []
            if scope:
                caller = (path, scope.start_point.row + 1, _symbol(scope))
                target = definitions.get(call.name)
                if not call.binding and target and caller[2] != "(callback)":
                    self.incoming[target].append((caller, line))
                steps.append(UsageStep(path=path, line=caller[1], name=caller[2]))
            if call.binding:
                steps.append(UsageStep(path=path, line=line, name=call.name))
                self._record(call.binding, path, steps, call.symbol)

    def connect(self, links: list[Link]) -> None:
        # Join by definition file, line and symbol. Never infer callers from spelling alone.
        for link in links:
            target = link.target
            caller = link.caller
            self.incoming[target.path, target.line, target.name].append(
                ((caller.path, caller.line, caller.name), link.line)
            )

    def _chain(self, site: UsageSite) -> UsageSite:
        if len(site.steps) < 2:
            return site
        fn = site.steps[0]
        current = (fn.path, fn.line, fn.name)
        visited = {current}
        prefix: list[UsageStep] = []
        for _ in range(3):
            previous = next(
                (item for item in self.incoming.get(current, []) if item[0] not in visited), None
            )
            if not previous:
                break
            current, line = previous
            visited.add(current)
            prefix.insert(0, UsageStep(path=current[0], line=line, name=current[2]))
        return site.model_copy(update={"steps": prefix + site.steps})

    def result(self) -> PackageInventory:
        traces: list[PackageTrace] = []
        for group in sorted(self.sites.keys() | self.declarations.keys()):
            items = self.sites[group]
            pins = self.groups[group]
            traces.append(
                PackageTrace(
                    ecosystem=group[0],
                    name=group[1],
                    manifests=sorted({p.path for p in pins}),
                    ambiguous=len({p.version for p in pins}) != 1,
                    sites=[
                        self._chain(site)
                        for site in sorted(items.values(), key=lambda s: not s.steps)
                    ],
                    declaration=self.declarations.get(group),
                )
            )
        return self.inventory.model_copy(
            update={
                "traces": traces,
                "scanned": self.scanned,
                "limited": self.limited
                or self.scanned < len(self.sources)
                or self.inventory.truncated
                or self.inventory.skipped > 0,
            }
        )
