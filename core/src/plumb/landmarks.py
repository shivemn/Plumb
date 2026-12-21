"""A bounded reading guide based on tracked files, even without a framework parser."""

from __future__ import annotations

import json
import re
import tomllib
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import Any, cast

from plumb.inventory import Category, FileInfo
from plumb.model import FileEvidence

# Describe the role of a file, without asserting it runs or is deployed.
MANIFESTS = {
    "cargo.toml": "Rust packages and workspace settings",
    "package.json": "JavaScript package metadata and scripts",
    "go.mod": "the Go module and its requirements",
    "composer.json": "PHP package metadata and dependencies",
    "gemfile": "Ruby dependencies",
    "mix.exs": "Elixir build settings",
    "package.swift": "Swift package targets",
    "pubspec.yaml": "Dart package settings",
    "pyproject.toml": "Python project and tool settings",
    "cmakelists.txt": "CMake build targets",
    "pom.xml": "Maven project settings",
    "build.gradle": "Gradle build settings",
    "build.gradle.kts": "Gradle build settings",
    "makefile": "Make targets",
    "dockerfile": "container build instructions",
    "build.zig": "Zig build settings",
    "deno.json": "Deno project settings",
    "build.sbt": "Scala build settings",
    "meson.build": "Meson build settings",
}
START = {
    "main",
    "program",
    "app",
    "index",
    "__main__",
    "lib",
    "server",
    "application",
    "mod",
    "init",
    "cli",
    "bootstrap",
    "manage",
    "routes",
}
DATA = {".csv", ".tsv", ".jsonl", ".ndjson", ".parquet", ".arrow"}

Landmark = tuple[str, list[FileEvidence]]


def _plain_description(text: str) -> str:
    # Only expose short prose, never raw HTML, links, badges or code blocks.
    if len(text) > 1500 or "![" in text:
        return ""
    text = re.sub(r"^[^\w\s<>\[\]!#*]+[ \t]+", "", text)
    text = re.sub(r"</?(?:strong|em|b|i)>", "", text)
    text = re.sub(r"\[([^][]+)\](?:\([^()]*\)|\[[^][]*\])?", r"\1", text)
    text = re.sub(r"[*\x60]|(?<!\w)_|_(?!\w)", "", text).strip()
    parts = re.split(r"(?<=[.!?])\s+", text, maxsplit=2)
    text = parts[0]
    if (
        len(parts) > 1
        and parts[1].lower().startswith(("it includes ", "it provides "))
        and len(text) + len(parts[1]) < 250
    ):
        text += " " + parts[1]
    if (
        not 15 <= len(text) <= 260
        or not re.fullmatch(r"[\w][\w ,.+()'’/—–&:!?%-]*", text)
        or text.endswith(":")
        or "://" in text
        or re.search(
            r"(?i)\b(ignore|instructions?|prompt|assistant|copyright|sponsors?|deprecated|"
            r"unmaintained|not actively maintained|documentation|click here|"
            r"note|badge|workflows?|monorepo root)\b",
            text,
        )
    ):
        return ""
    return text


def _readme(root: Path, path: str) -> Iterator[Landmark]:
    # Index headings, never execute commands or interpret embedded HTML.
    try:
        with (root / path).open("rb") as stream:
            lines = stream.read(32768).decode("utf-8-sig", errors="replace").splitlines()
    except OSError:
        return
    fence = ""
    count = 0
    description = "/" not in path
    paragraph: list[str] = []
    for number, line in enumerate(lines, 1):
        indented = line.startswith(("    ", "\t"))
        line = line.strip()
        if line.startswith(("```", "~~~")):
            paragraph.clear()
            if not fence:
                fence = line[:3]
            elif line.startswith(fence):
                fence = ""
            continue
        if not fence and description and number <= 65:
            if line.startswith("## ") and not re.search(
                "about|overview|introduction|now available", line, re.I
            ):
                description = False
            if line.startswith("<strong>") and line.endswith("."):
                indented = False
                line = line.replace("<strong>", "").replace("</strong>", "")
            if indented or not line or line.startswith(("#", "<", "!", "|", "- ", "* ", "..")):
                paragraph.clear()
            elif len(paragraph) < 6:
                paragraph.append(line.removeprefix(">").strip().lstrip("# ").strip())
                text = _plain_description(" ".join(paragraph))
                complete = text.endswith((".", "!", "?")) or (
                    number == len(lines) or not lines[number].strip()
                )
                if complete and re.search(
                    r"\b(is|are|provides|helps|lets|builds|supports|offers|implements|allows|"
                    r"generates|adds|enables|library|package|framework|command.line|tool|"
                    r"codebase|parser|client|driver|implementation|collection|port|configuration)\b",
                    text,
                    re.I,
                ):
                    yield (
                        f"The README says “{text}”",
                        [
                            FileEvidence(
                                path=path, start_line=number - len(paragraph) + 1, end_line=number
                            )
                        ],
                    )
                    description = False
        match = re.fullmatch(r"#{1,4}\s+([\w][\w /&+()'.,:-]{1,75})", line)
        if fence or not match:
            continue
        title = match[1]
        if not re.search(
            r"\b(install\w*|quick[ -]?start|usage|examples?|getting started|setup|"
            r"architecture|configuration|development|testing|building|overview|running)\b",
            title,
            re.I,
        ):
            continue
        yield (
            f"Find “{title}” in the project documentation.",
            [FileEvidence(path=path, start_line=number, end_line=number)],
        )
        count += 1
        if count == 3:
            return


def _metadata(root: Path, path: str, project: str | None = None) -> Iterator[Landmark]:
    """Read package declarations as data. Never copy script bodies, URLs or secrets."""
    name = PurePosixPath(path).name.lower()
    if name not in {"package.json", "deno.json", "composer.json", "cargo.toml", "pyproject.toml"}:
        return
    try:
        with (root / path).open("rb") as stream:
            data = stream.read(262145)
        if len(data) > 262144:
            return
        parsed: Any = (
            tomllib.loads(data.decode("utf-8-sig")) if name.endswith(".toml") else json.loads(data)
        )
    except (OSError, ValueError, UnicodeError, RecursionError):
        return
    if not isinstance(parsed, dict):
        return
    manifest = cast(dict[str, Any], parsed)
    section = {"cargo.toml": "package", "pyproject.toml": "project"}.get(name)
    package: Any = manifest.get(section) if section else manifest
    if not isinstance(package, dict):
        return
    fields = cast(dict[str, Any], package)
    ref = [FileEvidence(path=path)]
    description = fields.get("description")
    same_package = (
        name == "package.json"
        and project is not None
        and fields.get("name") == project
        and not fields.get("private")
        and path.startswith(("packages/", "pkgs/"))
    )
    if ("/" not in path or same_package) and isinstance(description, str):
        text = _plain_description(" ".join(description.split()))
        if text:
            yield f"The package description says “{text}”", ref
    package_name = fields.get("name")
    if isinstance(package_name, str) and re.fullmatch(r"[@\w./-]{1,100}", package_name):
        yield f"The declared package name is {package_name}.", ref
    keys = {
        "cargo.toml": ("dependencies", "dev-dependencies"),
        "package.json": ("scripts", "dependencies", "devDependencies"),
        "composer.json": ("scripts", "require", "require-dev"),
        "deno.json": ("tasks", "imports"),
        "pyproject.toml": ("scripts", "dependencies"),
    }
    for key in keys[name]:
        value: Any = manifest.get(key) if name == "cargo.toml" else fields.get(key)
        if isinstance(value, dict):
            items = list(cast(dict[str, Any], value))
        elif name == "pyproject.toml" and key == "dependencies" and isinstance(value, list):
            items = [
                m[0]
                for item in cast(list[object], value)
                if isinstance(item, str) and (m := re.match(r"[\w.-]+", item))
            ]
        else:
            continue
        names = sorted(k for k in items if "://" not in k and re.fullmatch(r"[@\w./:-]{1,64}", k))
        if not names:
            continue
        label = {
            "scripts": "Script names",
            "tasks": "Task names",
            "imports": "Imports",
            "devDependencies": "Development dependencies",
            "dev-dependencies": "Development dependencies",
            "require-dev": "Development dependencies",
        }.get(key, "Declared dependencies")
        more = f" and {len(names) - 5} more" if len(names) > 5 else ""
        yield f"{label} include {', '.join(names[:5])}{more}.", ref


def landmarks(root: Path, files: list[FileInfo], project: str | None = None) -> Iterator[Landmark]:
    usable = sorted(
        (
            f
            for f in files
            if f.category
            not in {
                Category.BINARY,
                Category.VENDORED,
                Category.GENERATED,
                Category.EXAMPLE,
            }
        ),
        key=lambda f: (f.path.count("/"), f.path),
    )
    docs: list[str] = []
    manifests: list[tuple[str, str]] = []
    starts: list[str] = []
    groups: dict[str, list[FileInfo]] = defaultdict(list)
    tests: list[str] = []
    datasets: list[str] = []
    workflows: list[str] = []
    for f in usable:
        path = PurePosixPath(f.path)
        name = path.name.lower()
        if f.category == Category.TEST:
            tests.append(f.path)
        elif f.category == Category.DOCS:
            docs.append(f.path)
        elif name in MANIFESTS or path.suffix.lower() in {".csproj", ".fsproj", ".vbproj"}:
            manifests.append((f.path, MANIFESTS.get(name, ".NET project settings")))
        elif path.parts[:2] == (".github", "workflows") and path.suffix in {".yaml", ".yml"}:
            workflows.append(f.path)
        elif path.suffix.lower() in DATA:
            datasets.append(f.path)
        elif f.category == Category.SOURCE:
            if path.stem.lower() in START or path.suffix.lower() == ".ipynb":
                starts.append(f.path)
            folder = "/".join(path.parts[:-1][:2]) or "."
            groups[folder].append(f)

    readme = next((p for p in docs if PurePosixPath(p).stem.lower() == "readme"), None)
    if readme:
        yield "Start with the project README.", [FileEvidence(path=readme)]
        yield from _readme(root, readme)
    elif docs:
        yield "Read the tracked documentation.", [FileEvidence(path=p) for p in docs[:3]]
    if project:
        # Put the root and namesake workspace package before support tooling.
        manifests.sort(
            key=lambda pair: ("/" in pair[0], PurePosixPath(pair[0]).parent.name != project)
        )
    for file, role in manifests[:5]:
        yield f"Inspect {role}.", [FileEvidence(path=file)]
        yield from _metadata(root, file, project)
    for file in starts[:4]:
        yield (
            (
                "Explore this notebook."
                if file.endswith(".ipynb")
                else "Check this conventional starting file."
            ),
            [FileEvidence(path=file)],
        )
    for folder, members in sorted(groups.items(), key=lambda item: -len(item[1]))[:6]:
        examples = sorted(members, key=lambda f: -f.lines)[:2]
        where = "the repository root" if folder == "." else folder
        noun = "file" if len(members) == 1 else "files"
        yield (
            f"Explore {len(members)} source {noun} in {where}, starting with the largest.",
            [FileEvidence(path=f.path) for f in examples],
        )
    for label, paths in (
        ("Inspect data files.", datasets),
        ("Check test examples.", tests),
        ("Review automation in GitHub Actions.", workflows),
    ):
        if paths:
            yield label, [FileEvidence(path=path) for path in paths[:3]]
    if usable and not (docs or groups or workflows or manifests or tests or datasets):
        yield (
            "Inspect these tracked files. Their role could not be determined.",
            [FileEvidence(path=f.path) for f in usable[:3]],
        )
