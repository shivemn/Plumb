"""Declared workspace members and local package boundaries, without running builds."""

from __future__ import annotations

import json
import re
import tomllib
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import cast

import yaml

from plumb.inventory import Category, FileInfo
from plumb.model import FileEvidence

Record = tuple[str, list[FileEvidence]]


@dataclass
class Workspace:
    members: dict[str, str] = field(default_factory=dict[str, str])  # folder -> manifest
    packages: dict[str, str] = field(default_factory=dict[str, str])  # unique JS name -> folder
    entries: dict[str, tuple[str, ...]] = field(default_factory=dict[str, tuple[str, ...]])
    records: list[Record] = field(default_factory=list[Record])

    def owner(self, path: str) -> str | None:
        return next((str(p) for p in PurePosixPath(path).parents if str(p) in self.members), None)

    def record_imports(self, links: Iterable[tuple[str, str, int]]) -> None:
        """Show one concrete import per pair of workspace members."""
        if len(self.members) < 2:
            return
        pairs: set[tuple[str, str]] = set()
        for source, target, line in links:
            left, right = self.owner(source), self.owner(target)
            if not left or not right or left == right or (left, right) in pairs:
                continue
            pairs.add((left, right))
            self.records.insert(
                len(pairs),
                (
                    f"{left} imports from {right} in {source}.",
                    [
                        FileEvidence(path=source, start_line=line, end_line=line),
                        FileEvidence(path=target),
                        FileEvidence(path=self.members[left]),
                        FileEvidence(path=self.members[right]),
                    ],
                ),
            )
            if len(pairs) == 5:
                break


def _object(value: object) -> dict[str, object]:
    return cast(dict[str, object], value) if isinstance(value, dict) else {}


def _strings(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [s for s in cast(list[object], value) if isinstance(s, str) and len(s) <= 160][:256]


def _matches(path: str, pattern: str) -> bool:
    pattern = pattern.removeprefix("./").rstrip("/")
    if pattern.endswith("/**"):
        return path.startswith(pattern[:-2])
    left, right = path.split("/"), pattern.split("/")
    return len(left) == len(right) and all(
        fnmatchcase(a, b) for a, b in zip(left, right, strict=True)
    )


def _targets(data: dict[str, object]) -> tuple[str, ...]:
    exports = data.get("exports")
    entry = _object(exports).get(".", exports)
    options = _object(entry)
    targets = [
        entry,
        *(options.get(k) for k in ("source", "import", "default", "require")),
        data.get("source"),
        data.get("module"),
        data.get("main"),
    ]
    return tuple(
        t.removeprefix("./")
        for t in targets
        if isinstance(t, str)
        and re.fullmatch(r"[\w./-]{1,160}", t)
        and ".." not in t
        and not t.startswith("/")
    )


def discover(root: Path, files: list[FileInfo]) -> Workspace:
    workspace = Workspace()
    paths = {
        f.path
        for f in files
        if f.size <= 512 * 1024 and f.category in {Category.CONFIG, Category.DATA}
    }
    roots = (
        "package.json",
        "pnpm-workspace.yaml",
        "Cargo.toml",
        "pyproject.toml",
        "go.work",
        "pom.xml",
    )
    configs: dict[str, dict[str, object]] = {}

    def read(path: str) -> dict[str, object]:
        if path in configs:
            return configs[path]
        obj: dict[str, object]
        try:
            text = (root / path).read_text("utf-8-sig")
            if path.endswith(".json"):
                obj = _object(json.loads(text))
            elif path.endswith(".toml"):
                obj = _object(tomllib.loads(text))
            elif path.endswith(".yaml"):
                obj = _object(yaml.safe_load(text))
            elif path == "go.work":
                uses: list[str] = []
                block = False
                for raw in text.splitlines():
                    line = raw.partition("//")[0].strip()
                    if line == "use (":
                        block = True
                    elif line == ")":
                        block = False
                    elif block or line.startswith("use "):
                        uses.append(line.removeprefix("use ").strip('" '))
                obj = {"members": uses}
            else:
                obj = {
                    "members": re.findall(
                        r"<module>\s*([^<\s]+)\s*</module>",
                        re.sub(r"<!--.*?-->", "", text, flags=re.S),
                    )
                }
        except (ValueError, OSError, RecursionError, yaml.YAMLError):
            obj = {}
        configs[path] = obj
        return obj

    js: dict[str, tuple[str, str]] = {}
    for config in roots:
        if config not in paths:
            continue
        data = read(config)
        manifest = {"pnpm-workspace.yaml": "package.json", "go.work": "go.mod"}.get(config, config)
        settings: dict[str, object] = data
        if config == "package.json":
            work = data.get("workspaces")
            settings = {"members": _object(work).get("packages", work)}
        elif config == "pnpm-workspace.yaml":
            settings = {"members": data.get("packages")}
        elif config == "Cargo.toml":
            settings = _object(data.get("workspace"))
        elif config == "pyproject.toml":
            settings = _object(_object(_object(data.get("tool")).get("uv")).get("workspace"))
        patterns = _strings(settings.get("members"))
        excluded = _strings(settings.get("exclude")) + [
            s[1:] for s in patterns if s.startswith("!")
        ]
        if not patterns:
            continue
        matched: list[str] = []
        for path in sorted(p for p in paths if p.endswith("/" + manifest)):
            folder = path.rsplit("/", 1)[0]
            if not any(_matches(folder, m) for m in patterns) or any(
                _matches(folder, m) for m in excluded
            ):
                continue
            if workspace.members.get(folder) == path:
                continue
            workspace.members[folder] = path
            matched.append(path)
            if manifest == "package.json" and len(js) < 500:
                name = read(path).get("name")
                if isinstance(name, str) and re.fullmatch(r"(?:@[\w.-]+/)?[\w.-]{1,100}", name):
                    js[folder] = (name, path)
        if matched:
            workspace.records.append(
                (
                    f"{config} matches {len(matched)} tracked member manifests.",
                    [FileEvidence(path=p) for p in [config, *matched[:4]]],
                )
            )
            for i in range(0, min(30, len(matched)), 5):
                group = matched[i : i + 5]
                names = [p.rsplit("/", 1)[0] for p in group]
                workspace.records.append(
                    (
                        "Member folders include " + ", ".join(names) + ".",
                        [FileEvidence(path=p) for p in [config, *group]],
                    )
                )
    counts = Counter(name for name, _ in js.values())
    for folder, (name, path) in js.items():
        if counts[name] == 1:
            workspace.packages[name] = folder
            workspace.entries[name] = _targets(read(path))
    for name, path in js.values():
        deps = _object(read(path).get("dependencies"))
        for dep in sorted(deps.keys() & workspace.packages.keys()):
            if dep == name or len(workspace.records) >= 30:
                continue
            target = workspace.members[workspace.packages[dep]]
            workspace.records.append(
                (
                    f"{name} lists {dep} as a dependency. Both have manifests in this workspace.",
                    [FileEvidence(path=path), FileEvidence(path=target)],
                )
            )
    return workspace
