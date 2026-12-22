"""Bounded package inventory. Never install, resolve or execute a repository's dependencies."""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Iterable, Iterator
from pathlib import Path, PurePosixPath
from typing import cast

from plumb.inventory import Category, FileInfo
from plumb.model import Ecosystem, PackageInventory, PackagePin

type Row = tuple[Ecosystem, str, str]
LOCKS = {
    "package-lock.json",
    "npm-shrinkwrap.json",
    "uv.lock",
    "poetry.lock",
    "Pipfile.lock",
    "Cargo.lock",
    "composer.lock",
    "packages.lock.json",
    "Gemfile.lock",
    "gradle.lockfile",
    "pnpm-lock.yaml",
    "yarn.lock",
}
MANIFESTS = {
    "package.json",
    "pyproject.toml",
    "go.mod",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "composer.json",
    "Cargo.toml",
}
MAX_PINS = 2000
MAX_FILES = 160
MAX_FILE = 4 * 1024 * 1024
MAX_BYTES = 16 * 1024 * 1024
_NAME = re.compile(r"@?[A-Za-z0-9_][A-Za-z0-9_./+:-]{0,199}")
_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+)*(?:[a-zA-Z][0-9]*)?(?:[+-][a-zA-Z0-9][\w.+-]*)?")
_SEMVER = re.compile(r"\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?(?:\+[a-zA-Z0-9.-]+)?")
_PYTHON = re.compile(r"([\w.-]+)(?:\[[^\]]+\])?\s*==\s*([\w.+-]+)")


def _obj(value: object) -> dict[str, object]:
    return cast(dict[str, object], value) if isinstance(value, dict) else {}


def _list(value: object) -> list[object]:
    return cast(list[object], value) if isinstance(value, list) else []


def _str(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _npm(data: dict[str, object], manifest: bool) -> Iterator[Row]:
    if manifest:
        for key in ("dependencies", "devDependencies", "optionalDependencies"):
            for name, version in _obj(data.get(key)).items():
                yield "npm", name, _str(version).removeprefix("=")
        return
    if "packages" in data:
        entries = _obj(data["packages"]).items()
        for key, raw in entries:
            if "node_modules/" not in key:
                continue
            pkg = _obj(raw)
            if pkg.get("link"):
                continue
            name = _str(pkg.get("name")) or key.rsplit("node_modules/", 1)[-1]
            origin = _str(pkg.get("resolved"))
            public = not origin or origin.startswith(
                ("https://registry.npmjs.org/", "https://registry.yarnpkg.com/")
            )
            yield "npm", name, _str(pkg.get("version")) if public else ""
        return
    stack = list(_obj(data.get("dependencies")).items())
    while stack:
        name, raw = stack.pop()
        pkg = _obj(raw)
        yield "npm", name, _str(pkg.get("version"))
        stack.extend(_obj(pkg.get("dependencies")).items())


def _python(spec: str) -> Row:
    # Conditional pins can describe different platforms, so preserve every exact version.
    raw = spec.split(";", 1)[0].split("#", 1)[0].split("--hash", 1)[0].rstrip(" \t\\")
    match = _PYTHON.fullmatch(raw.strip())
    return ("PyPI", match[1], match[2]) if match else ("PyPI", "", "")


def _toml(file: str, data: dict[str, object]) -> Iterator[Row]:
    if file == "pyproject.toml":
        project = _obj(data.get("project"))
        for group in [
            project.get("dependencies"),
            *_obj(project.get("optional-dependencies")).values(),
            *_obj(data.get("dependency-groups")).values(),
        ]:
            for spec in _list(group):
                yield _python(_str(spec))
        poetry = _obj(_obj(data.get("tool")).get("poetry"))
        for name, spec in _obj(poetry.get("dependencies")).items():
            if name != "python":
                yield "PyPI", name, _str(spec).removeprefix("==")
        return
    if file == "Cargo.toml":
        for section in ("dependencies", "build-dependencies", "dev-dependencies"):
            for name, spec in _obj(data.get(section)).items():
                options = _obj(spec)
                version = _str(spec) or _str(options.get("version"))
                # Bare Cargo requirements use caret semantics.
                exact = version.startswith("=") and not {"path", "git", "registry"} & options.keys()
                yield (
                    "crates.io",
                    _str(options.get("package")) or name,
                    version[1:] if exact else "",
                )
        return
    for item in _list(data.get("package")):
        pkg = _obj(item)
        source = pkg.get("source")
        if file == "Cargo.lock":
            if source != "registry+https://github.com/rust-lang/crates.io-index":
                continue
            ecosystem: Ecosystem = "crates.io"
        else:
            info = _obj(source)
            if (
                file == "uv.lock"
                and _str(info.get("registry")).rstrip("/") != "https://pypi.org/simple"
            ):
                continue
            if file == "poetry.lock" and info:
                continue
            ecosystem = "PyPI"
        yield ecosystem, _str(pkg.get("name")), _str(pkg.get("version"))


def _json(file: str, data: dict[str, object]) -> Iterator[Row]:
    if file in {"package.json", "package-lock.json", "npm-shrinkwrap.json"}:
        yield from _npm(data, file == "package.json")
    elif file == "Pipfile.lock":
        for group in ("default", "develop"):
            for name, dep in _obj(data.get(group)).items():
                yield _python(name + _str(_obj(dep).get("version")))
    elif file == "packages.lock.json":
        for framework in _obj(data.get("dependencies")).values():
            for name, raw in _obj(framework).items():
                yield "NuGet", name, _str(_obj(raw).get("resolved"))
    elif file == "composer.lock":
        for key in ("packages", "packages-dev"):
            for item in _list(data.get(key)):
                pkg = _obj(item)
                yield "Packagist", _str(pkg.get("name")), _str(pkg.get("version")).removeprefix("v")
    elif file == "composer.json":
        for key in ("require", "require-dev"):
            for name, raw in _obj(data.get(key)).items():
                if "/" in name:
                    yield "Packagist", name, _str(raw).removeprefix("v")


def _go(text: str) -> Iterator[Row]:
    block = ""
    replaced: set[str] = set()
    requires: list[tuple[str, str]] = []
    for line in text.splitlines():
        words = line.split("//", 1)[0].split()
        if not words:
            continue
        if words[0] == ")":
            block = ""
            continue
        if len(words) == 2 and words[1] == "(":
            block = words[0]
            continue
        action = block or words.pop(0)
        if action == "require" and len(words) == 2:
            requires.append((words[0], words[1]))
        if action == "replace" and words:
            replaced.add(words[0])
    for name, version in requires:
        yield "Go", name, "" if name in replaced else version.removeprefix("v")


def _parents(file: str, data: dict[str, object], parents: dict[str, set[str]]) -> None:
    """Declared parent names, not proof that a particular branch executes."""

    def add(child: str, parent: str) -> None:
        if not _NAME.fullmatch(child) or not _NAME.fullmatch(parent) or child == parent:
            return
        if file in {"uv.lock", "poetry.lock"}:
            child = re.sub(r"[-_.]+", "-", child).lower()
            parent = re.sub(r"[-_.]+", "-", parent).lower()
        values = parents.setdefault(child, set())
        if len(values) < 6:
            values.add(parent)

    if file in {"package-lock.json", "npm-shrinkwrap.json"}:
        for key, raw in _obj(data.get("packages")).items():
            if "node_modules/" not in key:
                continue
            pkg = _obj(raw)
            parent = _str(pkg.get("name")) or key.rsplit("node_modules/", 1)[-1]
            for child in _obj(pkg.get("dependencies")):
                add(child, parent)
        if "packages" not in data:
            stack = list(_obj(data.get("dependencies")).items())
            while stack:
                parent, raw = stack.pop()
                for child in _obj(_obj(raw).get("requires")):
                    add(child, parent)
                stack.extend(_obj(_obj(raw).get("dependencies")).items())
    elif file in {"uv.lock", "poetry.lock", "Cargo.lock"}:
        for raw in _list(data.get("package")):
            package = _obj(raw)
            source = package.get("source")
            if file == "uv.lock" and "registry" not in _obj(source):
                continue
            if file == "Cargo.lock" and not source:
                continue
            parent = _str(package.get("name"))
            deps = package.get("dependencies")
            for dep in _list(deps):
                add(_str(_obj(dep).get("name")) or _str(dep).partition(" ")[0], parent)
            for dep in _obj(deps):
                add(dep, parent)
    elif file == "composer.lock":
        for group in ("packages", "packages-dev"):
            for raw in _list(data.get(group)):
                for child in _obj(_obj(raw).get("require")):
                    add(child, _str(_obj(raw).get("name")))


def _rows(
    file: str, text: str, parents: dict[str, set[str]], namespaces: dict[str, list[str]]
) -> Iterator[Row]:
    if file.endswith(".json") or file in {"composer.lock", "Pipfile.lock"}:
        data: object = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("expected object")
        payload = cast(dict[str, object], data)
        _parents(file, payload, parents)
        if file == "composer.lock":
            for key in ("packages", "packages-dev"):
                for item in _list(payload.get(key)):
                    pkg = _obj(item)
                    psr = _obj(_obj(pkg.get("autoload")).get("psr-4"))
                    namespaces[_str(pkg.get("name"))] = [s for s in psr if 0 < len(s) <= 200][:12]
        yield from _json(file, payload)
    elif file.endswith(".toml") or file in {"uv.lock", "poetry.lock", "Cargo.lock"}:
        payload = tomllib.loads(text)
        _parents(file, payload, parents)
        yield from _toml(file, payload)
    elif file == "go.mod":
        yield from _go(text)
    elif file == "pom.xml":
        from xml.etree import ElementTree

        if "<!DOCTYPE" in text or "<!ENTITY" in text:
            raise ValueError("unsupported declaration")
        try:
            root = ElementTree.fromstring(text)
        except ElementTree.ParseError as error:
            raise ValueError("invalid POM") from error
        for dep in root.findall("./{*}dependencies/{*}dependency"):
            group = dep.findtext("{*}groupId", "").strip()
            name = dep.findtext("{*}artifactId", "").strip()
            yield "Maven", group + ":" + name, dep.findtext("{*}version", "").strip()
    elif file.startswith("build.gradle"):
        for line in text.splitlines():
            match = re.match(
                r"""\s*(?:implementation|api|compileOnly|runtimeOnly|testImplementation|kapt|annotationProcessor)\s*\(?\s*["']([\w.-]+:[\w.-]+):([^"']+)["']""",
                line,
            )
            if match:
                yield "Maven", match[1], match[2]
    elif file == "gradle.lockfile":
        for line in text.splitlines():
            match = re.match(r"^([\w.-]+:[\w.-]+):([^=]+)=", line)
            if match:
                yield "Maven", match[1], match[2]
    elif file == "Gemfile.lock":
        gems = False
        for line in text.splitlines():
            if line and not line.startswith(" "):
                gems = line == "GEM"
            match = re.fullmatch(r"    ([\w.-]+) \(([^)]+)\)", line)
            if gems and match:
                yield "RubyGems", match[1], match[2]
    elif file == "pnpm-lock.yaml":
        # v6+ package keys, without deserializing arbitrary YAML tags or aliases.
        inside = False
        for line in text.splitlines():
            if line and not line.startswith((" ", "#")):
                inside = line == "packages:"
            if inside and line.startswith("  ") and not line.startswith("   "):
                key = line.strip().split(":")[0].strip("'\"").lstrip("/").split("(")[0]
                name, _, version = key.rpartition("@")
                yield "npm", name, version
    elif file == "yarn.lock":
        name = ""
        for line in text.splitlines():
            if line and not line.startswith((" ", "#")):
                key = line.split(",", 1)[0].strip('"')
                name = (
                    key.split("@", 2)[0]
                    if not key.startswith("@")
                    else "@" + key[1:].split("@", 1)[0]
                )
                if any(
                    token in line
                    for token in ("@workspace:", "@file:", "@git", "@https:", "@link:")
                ):
                    name = ""
            elif name and line.startswith(("  version ", "  version: ")):
                yield "npm", name, line.split()[-1].strip('"')
    else:
        for line in text.splitlines():
            if line.strip() and not line.lstrip().startswith(("#", "-")):
                yield _python(line)


def _pin(row: Row, path: str, locked: bool) -> PackagePin | None:
    ecosystem, name, version = row
    if not _NAME.fullmatch(name) or not version.isascii() or len(version) > 100:
        return None
    if ecosystem == "PyPI":
        name = re.sub(r"[-_.]+", "-", name).lower()
    if ecosystem == "Maven" and not re.fullmatch(r"[\w.-]+:[\w.-]+", name):
        return None
    if ecosystem == "npm" and not re.fullmatch(r"(?:@[\w.-]+/)?[\w.-]+", name):
        return None
    pattern = _SEMVER if ecosystem in {"npm", "crates.io", "Go"} else _VERSION
    if not pattern.fullmatch(version) or version.endswith(("-SNAPSHOT", "+")):
        return None
    return PackagePin(ecosystem=ecosystem, name=name, version=version, path=path, locked=locked)


def package_inventory(root: Path, files: Iterable[FileInfo]) -> PackageInventory:
    candidates: list[tuple[bool, str, int]] = []
    for file in files:
        path = PurePosixPath(file.path)
        if file.category in {Category.EXAMPLE, Category.VENDORED, Category.BINARY, Category.TEST}:
            continue
        if {
            "vendor",
            "node_modules",
            "fixtures",
            "__fixtures__",
            "examples",
            "samples",
            "tests",
            "dist",
            "build",
            "target",
            "demos",
        } & set(path.parts[:-1]):
            continue
        if path.name in LOCKS | MANIFESTS or re.fullmatch(
            r"requirements[\w.-]*\.(txt|in)", path.name
        ):
            candidates.append((path.name not in LOCKS, file.path, file.size))
    pins: list[PackagePin] = []
    unresolved = 0
    skipped = max(0, len(candidates) - MAX_FILES)
    budget = MAX_BYTES
    truncated = False
    for manifest, path, size in sorted(
        candidates, key=lambda item: (item[0], item[1].count("/"), item[1])
    )[:MAX_FILES]:
        if size > min(MAX_FILE, budget):
            skipped += 1
            continue
        budget -= size
        seen: set[Row] = set()
        try:
            text = (root / path).read_text(encoding="utf-8-sig")
            parents: dict[str, set[str]] = {}
            namespaces: dict[str, list[str]] = {}
            for row in _rows(PurePosixPath(path).name, text, parents, namespaces):
                pin = _pin(row, path, not manifest)
                if not pin:
                    unresolved += 1
                    continue
                if row in seen:
                    continue
                if len(pins) >= MAX_PINS:
                    truncated = True
                    break
                seen.add(row)
                if pin.name in namespaces:
                    pin = pin.model_copy(update={"namespaces": namespaces[pin.name]})
                names = parents.get(pin.name)
                pins.append(pin.model_copy(update={"parents": sorted(names)}) if names else pin)
            if not manifest and not seen:
                skipped += 1
        except (OSError, ValueError, OverflowError, RecursionError):
            skipped += 1
        if truncated:
            break
    return PackageInventory(pins=pins, unresolved=unresolved, skipped=skipped, truncated=truncated)
