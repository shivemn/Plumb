"""Decide what kind of repo this is, from what the other stages found.

The kind decides which section leads the report: a system design diagram
for a service, the public API for a library, and so on. Every decision
comes with the clues behind it, and a repo that matches nothing is called
unknown rather than forced into a kind.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from plumb.deps import Dependency
from plumb.entrypoints import OPTIONAL_COMMAND, EntryKind, EntryPoint
from plumb.inventory import Category, FileInfo
from plumb.model import RepoKind
from plumb.system import Clue, Role, System
from plumb.workspaces import Workspace

SMALL_SOURCE_LINES = 300

_WEBSITE_DEPS = {"astro", "next", "gatsby", "@sveltejs/kit", "nuxt", "@remix-run/react", "vite"}
_MANIFESTS = {
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "package.json",
}
_DESIGN_ASSETS = (".svg", ".svgz", ".ai", ".sketch", ".psd", ".eps", ".avif", ".bmp", ".tiff")
_RUNNING = {EntryKind.HTTP, EntryKind.CONSUMER, EntryKind.SCHEDULED}


@dataclass(frozen=True)
class KindDecision:
    kind: RepoKind
    reason: str
    clues: tuple[Clue, ...]


def _clue(entry: EntryPoint) -> Clue:
    return Clue(entry.path, entry.line, entry.name)


def _required(commands: list[EntryPoint]) -> list[EntryPoint]:
    """Commands that work without an optional extra.

    A script behind a [cli] extra, such as `httpx = "httpx:main"`, makes the
    function it points at optional too, so the click command `main` it names
    is left out with it.
    """
    optional = [e for e in commands if e.framework == OPTIONAL_COMMAND]
    targets = {e.name.rsplit(":", 1)[-1].rstrip(")") for e in optional if ":" in e.name}
    return [e for e in commands if e.framework != OPTIONAL_COMMAND and e.name not in targets]


def _package_role(
    root: Path,
    files: list[FileInfo],
    entries: list[EntryPoint],
    deps: list[Dependency],
    *,
    docker_only: bool,
) -> KindDecision | None:
    """Prefer declared package targets over indirect clues such as build tools."""
    paths = {
        f.path
        for f in files
        if f.size and f.category in {Category.CONFIG, Category.SOURCE, Category.DATA}
    }

    def read(path: str) -> str:
        if path not in paths:
            return ""
        with (root / path).open("rb") as stream:
            return stream.read(262144).decode("utf-8-sig", errors="replace")

    def metadata(path: str) -> dict[str, object]:
        try:
            raw: object = json.loads(read(path) or "{}")
        except (ValueError, RecursionError):
            return {}
        return cast(dict[str, object], raw) if isinstance(raw, dict) else {}

    def decision(kind: RepoKind, reason: str, path: str, other: str = "") -> KindDecision:
        return KindDecision(kind, reason, tuple(Clue(p, 1, reason) for p in (path, other) if p))

    lib = RepoKind.LIBRARY
    commands = [e for e in entries if e.kind == EntryKind.COMMAND and "/" not in e.path]
    if "go.mod" in paths:
        mains = [
            e
            for e in entries
            if e.framework == "go" and e.kind == EntryKind.MAIN and "/" not in e.path
        ]
        if mains:
            main = mains[0]
            code = read(main.path)
            if '"github.com/gin-gonic/gin"' in code:
                router = re.search(r"(?m)^\s*(\w+)\s*:=\s*gin\.(?:New|Default)\(", code)
                if router and re.search(
                    rf"(?m)^\s*(?:if\s+)?(?:\w+\s*:?=\s*)?{router[1]}\.Run(?:TLS)?\(", code
                ):
                    return decision(RepoKind.SERVICE, "a Go main starts a Gin server", main.path)
            if "os.Args" in read(main.path) and re.search(
                r"\b(?:ParseOptions|SetArgs|ParseFlags)\(", read(main.path)
            ):
                return decision(
                    RepoKind.CLI,
                    "a Go main package processing command-line arguments",
                    main.path,
                    "go.mod",
                )
            if re.search(
                r'(?m)^\s*(?:import\s+)?"(?:flag|[^"]*/(?:cobra|cli|pflag|go-flags)(?:/v\d+)?)"',
                read(main.path),
            ):
                return decision(
                    RepoKind.CLI,
                    "a Go main package with a command-line parser",
                    main.path,
                    "go.mod",
                )
        else:
            go = sorted(p for p in paths if "/" not in p and p.endswith(".go"))
            if go and re.search(r"(?m)^package\s+(?!main\b)\w+", read(go[0])):
                return decision(lib, "a Go module with an importable root package", "go.mod", go[0])

            if not go and not any(e.kind == EntryKind.MAIN for e in entries):
                for path in sorted(p for p in paths if p.endswith(".go"))[:30]:
                    if re.search(r"(?m)^package\s+(?!main\b)\w+", read(path)):
                        return decision(lib, "a Go module exposing subpackages", "go.mod", path)

    cargo = read("Cargo.toml")
    if cargo and re.search(
        r"(?m)^\s*(?:clap|argh|structopt|pico-args)\s*=|\[dependencies\.(?:clap|argh|structopt)\]",
        cargo,
    ):
        target = next(
            (
                p
                for p in sorted(paths)
                if p == "src/main.rs" or re.fullmatch(r"src/bin/(?:[^/]+/main|[^/]+)\.rs", p)
            ),
            None,
        )
        if target:
            return decision(
                RepoKind.CLI, "a Rust binary with a command-line parser", "Cargo.toml", target
            )
    if cargo and re.search(r"(?m)^\[\[bin\]\]", cargo) and "src/lib.rs" not in paths:
        for target in re.findall(r'(?m)^path\s*=\s*"([^"]*main\.rs)"', cargo):
            if (
                target in paths
                and re.search(r"(?m)^fn main\s*\(", read(target))
                and re.search(r"\b(?:args_os|args|flags)::?\w*|\benv::args", read(target))
            ):
                return decision(
                    RepoKind.CLI,
                    "a declared Rust binary that reads arguments",
                    "Cargo.toml",
                    target,
                )
    if commands and docker_only and not any(e.framework == OPTIONAL_COMMAND for e in commands):
        return KindDecision(
            RepoKind.CLI, "an installed command packaged in a container", (_clue(commands[0]),)
        )
    if docker_only:
        return None

    if (
        "artisan" in paths
        and "routes/web.php" in paths
        and "laravel/framework" in read("composer.json")
    ):
        return decision(RepoKind.SERVICE, "Laravel web routes", "routes/web.php", "composer.json")
    if (
        "src/main.ts" in paths
        and "NestFactory.create" in read("src/main.ts")
        and ".listen(" in read("src/main.ts")
    ):
        return decision(RepoKind.SERVICE, "a Nest application starts a listener", "src/main.ts")

    # An installable library may also ship a CLI or build its demos with Vite.
    package = metadata("package.json")
    if package:
        if package.get("name") and not package.get("private") and not package.get("bin"):
            entry = package.get("main", "index.js")
            if isinstance(entry, str):
                path = entry.removeprefix("./")
                if path.endswith((".js", ".cjs")) and re.search(
                    r"(?m)^\s*(?:module\.exports\s*=|exports\.\w+\s*=)", read(path)
                ):
                    return decision(
                        lib, "a CommonJS package exporting its entry point", "package.json", path
                    )
        if package.get("exports") and not package.get("private"):
            detail = "a JavaScript package declaring exports"
            if package.get("bin"):
                detail += " and a companion command"
            return decision(lib, detail, "package.json")
        if package.get("private") and (package.get("workspaces") or "pnpm-workspace.yaml" in paths):
            for manifest in sorted(
                p for p in paths if re.fullmatch(r"(?:pkgs|packages)/[^/]+/package.json", p)
            )[:40]:
                member = metadata(manifest)
                if not member.get("private") and member.get("exports") and not member.get("bin"):
                    return decision(
                        lib,
                        "a JavaScript workspace with exported packages",
                        manifest,
                        "package.json",
                    )
        if (
            package.get("private")
            and any(
                d.path == "package.json" and d.name in {"react-scripts", "@angular/core", "svelte"}
                for d in deps
            )
            and any(
                p in paths for p in ("src/index.js", "src/index.html", "src/main.js", "src/main.ts")
            )
        ):
            return decision(
                RepoKind.WEBSITE,
                "a front-end application with a browser entry point",
                "package.json",
            )
    if (
        commands
        and "pyproject.toml" in paths
        and re.search(
            r"Topic :: Software Development :: (?:Libraries|Application Frameworks)",
            read("pyproject.toml"),
        )
    ):
        return decision(
            lib,
            "a Python package classified as a library with a companion command",
            "pyproject.toml",
        )
    if commands:
        return None

    composer = metadata("composer.json")
    if "autoload" in composer and composer.get("type", "library") == "library":
        return decision(lib, "a Composer library with autoloaded PHP code", "composer.json")
    if (
        "mix.exs" in paths
        and any(p.startswith("lib/") and p.endswith(".ex") for p in paths)
        and ":phoenix" not in read("mix.exs")
    ):
        return decision(lib, "an Elixir Mix project with modules under lib", "mix.exs")
    if (
        "Package.swift" in paths
        and ".library(" in read("Package.swift")
        and ".executable(" not in read("Package.swift")
    ):
        return decision(lib, "a Swift package declaring a library product", "Package.swift")
    if (
        "CMakeLists.txt" in paths
        and re.search(r"(?im)^\s*add_library\s*\(", read("CMakeLists.txt"))
        and not re.search(r"(?im)^\s*add_executable\s*\((?![^\n]*\btest\.)", read("CMakeLists.txt"))
    ):
        return decision(lib, "CMake library targets", "CMakeLists.txt")
    for p in sorted(paths):
        if (
            p.endswith(".gemspec")
            and "/" not in p
            and "_layouts/home.html" in paths
            and "jekyll" in read(p).lower()
        ):
            return decision(
                RepoKind.WEBSITE, "a Jekyll theme with page layouts", p, "_layouts/home.html"
            )
        if (
            "/" not in p
            and p.endswith(".gemspec")
            and any(f.startswith("lib/") and f.endswith(".rb") for f in paths)
        ):
            return decision(lib, "a Ruby gem with library code", p)
        if p.endswith(".csproj") and p.count("/") <= 2:
            project = read(p)
            if re.search(
                r"<(?:PackageId|PackageTags|PackageLicenseExpression)>", project
            ) and not re.search(r"<OutputType>\s*(?:Win)?Exe", project, re.I):
                return decision(lib, "a .NET project with NuGet package metadata", p)
    return None


def decide_kind(
    files: list[FileInfo],
    entry_points: list[EntryPoint],
    system: System,
    deps: list[Dependency],
    root: Path | None = None,
    workspace: Workspace | None = None,
) -> KindDecision:
    source = [f for f in files if f.category is Category.SOURCE]
    source_lines = sum(f.lines for f in source)
    docs = [f for f in files if f.category is Category.DOCS]

    if not source:
        datasets = [
            f
            for f in files
            if f.category == Category.DATA
            and f.path.lower().endswith((".csv", ".tsv", ".parquet", ".jsonl", ".ndjson", ".arrow"))
        ]
        if datasets:
            return KindDecision(
                RepoKind.DATA,
                "tabular or record data and no recognized application source",
                tuple(Clue(f.path, 1, "dataset") for f in datasets[:3]),
            )
        # Illustrations and their editable originals often accompany Markdown guides.
        if any(
            f.category == Category.DATA
            and not f.path.startswith(".")
            and not f.path.lower().endswith((*_DESIGN_ASSETS, ".gitignore"))
            for f in files
        ):
            return KindDecision(RepoKind.UNKNOWN, "unclassified files", ())
        clues = tuple(Clue(f.path, 1, "documentation") for f in docs[:3])
        if clues:
            return KindDecision(
                RepoKind.DOCS, "documentation with no recognized application source", clues
            )
        return KindDecision(RepoKind.UNKNOWN, "no recognized source code or documents", ())

    # A sample server or CI image alone doesn't make an installable package a service.
    services = system.of(Role.SERVICE)
    if any(f.path in _MANIFESTS | {"go.mod", "Cargo.toml"} for f in files):
        support = {
            "benchmarks",
            "bench",
            "examples",
            "fixtures",
            "runtime-tests",
            "test_utils",
            "playground",
            "demos",
            ".github",
            ".oss-scanner",
        }

        def primary(path: str) -> bool:
            return support.isdisjoint(path.lower().split("/")[:-1])

        services = [s for s in services if any(primary(c.path) for c in s.clues)]
        entry_points = [e for e in entry_points if primary(e.path)]
    # A large handbook may include link validators and formatting helpers.
    # Do not let those scripts define the purpose of the entire project.
    if (
        not services
        and all(f.path.startswith(("scripts/", "tools/")) for f in source)
        and all(e.kind == EntryKind.MAIN for e in entry_points)
    ):
        for doc in docs:
            if doc.path.lower() in {"readme.md", "readme.rst", "readme"} and doc.lines > max(
                200, source_lines
            ):
                return KindDecision(
                    RepoKind.DOCS,
                    "the root README outweighs all code, which is confined to tooling folders",
                    (Clue(doc.path, 1, "primary documentation"),),
                )
    running = [e for e in entry_points if e.kind in _RUNNING]
    docker_only = bool(services) and all(
        clue.path.split("/")[-1] == "Dockerfile" for part in services for clue in part.clues
    )
    if root is not None and not running and (not services or docker_only):
        role = _package_role(root, files, entry_points, deps, docker_only=docker_only)
        if role:
            return role
    if services or running:
        clues = [c for part in services for c in part.clues[:1]]
        clues += [_clue(e) for e in running[: max(0, 3 - len(clues))]]
        what: list[str] = []
        if services:
            what.append(f"{len(services)} deployable service(s)")
        if running:
            what.append(f"{len(running)} route(s), consumer(s) or scheduled job(s)")
        return KindDecision(RepoKind.SERVICE, " and ".join(what), tuple(clues[:3]))

    all_commands = [e for e in entry_points if e.kind is EntryKind.COMMAND]
    commands = _required(all_commands)
    if commands:
        return KindDecision(
            RepoKind.CLI,
            f"{len(commands)} command(s) and no routes or services",
            tuple(_clue(e) for e in commands[:3]),
        )

    # Cargo also describes workspaces and applications. Only infer a library
    # from the conventional root library target without a binary target.
    rust = {f.path for f in source if f.language == "rust"}
    if (
        "src/lib.rs" in rust
        and "src/main.rs" not in rust
        and not any(path.startswith("src/bin/") for path in rust)
        and any(f.path == "Cargo.toml" for f in files)
    ):
        return KindDecision(
            RepoKind.LIBRARY,
            "a Cargo manifest and a conventional Rust library root",
            (Clue("Cargo.toml", 1, "Cargo manifest"), Clue("src/lib.rs", 1, "Rust library root")),
        )

    if workspace and "src/main.rs" not in rust:
        members = sorted(
            d
            for d, m in workspace.members.items()
            if m.endswith("/Cargo.toml") and f"{d}/src/lib.rs" in rust
        )
        if members and not any(p.endswith("/src/main.rs") or "/src/bin/" in p for p in rust):
            return KindDecision(
                RepoKind.LIBRARY,
                "a Cargo workspace with library targets",
                (
                    Clue("Cargo.toml", 1, "workspace"),
                    Clue(workspace.members[members[0]], 1, "member manifest"),
                    Clue(f"{members[0]}/src/lib.rs", 1, "library target"),
                ),
            )

    notebooks = [f for f in source if f.language == "notebook"]
    if notebooks and sum(f.lines for f in notebooks) * 2 >= source_lines:
        return KindDecision(
            RepoKind.DATA,
            f"{len(notebooks)} notebook(s) make up most of the code",
            tuple(Clue(f.path, 1, "notebook") for f in notebooks[:3]),
        )

    website = [d for d in deps if d.name in _WEBSITE_DEPS and d.path == "package.json"]
    if website:
        return KindDecision(
            RepoKind.WEBSITE,
            "a front-end build tool and no back-end service",
            tuple(Clue(d.path, d.line, f"dependency {d.name}") for d in website[:3]),
        )

    if any(f.path == "index.html" for f in source) and all(
        f.language in {"html", "css", "javascript", "typescript"} for f in source
    ):
        return KindDecision(
            RepoKind.WEBSITE,
            "a static HTML entry page",
            (Clue("index.html", 1, "HTML entry page"),),
        )

    if source_lines < SMALL_SOURCE_LINES:
        largest = sorted(source, key=lambda f: -f.lines)[:3]
        return KindDecision(
            RepoKind.SMALL,
            f"{source_lines} lines of source code",
            tuple(Clue(f.path, 1, f"{f.lines} lines") for f in largest),
        )

    manifests = [f for f in files if f.path.rsplit("/", 1)[-1] in _MANIFESTS and "/" not in f.path]
    if manifests and all_commands:
        return KindDecision(
            RepoKind.LIBRARY,
            "a package definition whose only command needs an optional extra",
            tuple(_clue(e) for e in all_commands[:3]),
        )
    if manifests:
        return KindDecision(
            RepoKind.LIBRARY,
            "a package definition and no commands, routes or services",
            tuple(Clue(f.path, 1, "package definition") for f in manifests[:3]),
        )
    return KindDecision(RepoKind.UNKNOWN, "no package definition, commands or services", ())
