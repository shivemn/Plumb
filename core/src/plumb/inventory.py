"""List a repo's files and sort them into kinds.

Only files tracked by git are counted. Vendored, generated and binary files
are kept in the inventory but marked, so later stages can skip them and the
report can say they were skipped.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath

from plumb.gitutil import git


class Category(StrEnum):
    SOURCE = "source"
    TEST = "test"
    EXAMPLE = "example"
    CONFIG = "config"
    DOCS = "docs"
    DATA = "data"
    VENDORED = "vendored"
    GENERATED = "generated"
    BINARY = "binary"


@dataclass(frozen=True)
class FileInfo:
    path: str  # from the repo root, forward slashes
    language: str | None
    category: Category
    lines: int
    size: int


LANGUAGES: dict[str, str] = {
    ".py": "python", ".pyi": "python",
    ".java": "java", ".kt": "kotlin", ".kts": "kotlin", ".scala": "scala",
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".mts": "typescript",
    ".go": "go", ".rs": "rust", ".rb": "ruby", ".php": "php", ".cs": "csharp",
    ".c": "c", ".h": "c", ".cpp": "cpp", ".cc": "cpp", ".hpp": "cpp",
    ".swift": "swift", ".r": "r", ".jl": "julia", ".lua": "lua", ".dart": "dart",
    ".sh": "shell", ".bash": "shell", ".ps1": "powershell",
    ".sql": "sql", ".html": "html", ".css": "css", ".scss": "css", ".vue": "vue", ".astro": "astro",
    ".svelte": "svelte", ".ipynb": "notebook", ".cts": "typescript", ".cxx": "cpp",
    ".hh": "cpp", ".hxx": "cpp", ".cu": "cuda", ".cuh": "cuda", ".zig": "zig",
    ".ex": "elixir", ".exs": "elixir", ".erl": "erlang", ".hrl": "erlang",
    ".fs": "fsharp", ".fsx": "fsharp", ".vb": "visualbasic", ".clj": "clojure",
    ".cljs": "clojure", ".cljc": "clojure", ".hs": "haskell", ".lhs": "haskell",
    ".ml": "ocaml", ".mli": "ocaml", ".nim": "nim", ".cr": "crystal",
    ".sol": "solidity", ".groovy": "groovy", ".pl": "perl", ".pm": "perl",
    ".f90": "fortran", ".f95": "fortran", ".f03": "fortran", ".tf": "terraform",
    ".hcl": "hcl", ".proto": "protobuf", ".graphql": "graphql", ".gql": "graphql",
    ".zsh": "shell", ".fish": "fish", ".elm": "elm", ".gd": "gdscript",
    ".vhd": "vhdl", ".vhdl": "vhdl", ".sv": "systemverilog", ".nix": "nix",
}  # fmt: skip

_VENDORED_DIRS = frozenset({
    "node_modules", "vendor", "third_party", "third-party", "bower_components",
    ".venv", "venv", "site-packages", "Pods",
})  # fmt: skip
_GENERATED_DIRS = frozenset({"dist", "build", "target", "out", ".next", "__pycache__", "coverage"})
_LOCK_FILES = frozenset({
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock",
    "Pipfile.lock", "Cargo.lock", "go.sum", "composer.lock", "Gemfile.lock",
})  # fmt: skip
_CONFIG_NAMES = frozenset({
    "dockerfile", "makefile", "pom.xml", "build.gradle", "settings.gradle", "pyproject.toml",
    "setup.py", "setup.cfg", "package.json", "tsconfig.json", "go.mod", "cargo.toml",
    "procfile", "render.yaml", "fly.toml", "vercel.json", "netlify.toml", ".gitignore",
    ".gitattributes", ".dockerignore", ".editorconfig", "requirements.txt",
    "composer.json", "gemfile", "cmakelists.txt", "pubspec.yaml", "mix.exs",
    "package.swift", "build.zig", "build.sbt", "dune-project", "meson.build",
    "deno.json", "deno.jsonc", "justfile", "rakefile", "podfile", "vcpkg.json",
})  # fmt: skip
_CONFIG_SUFFIXES = frozenset({".yml", ".yaml", ".toml", ".ini", ".cfg", ".properties", ".env"})
_DOC_SUFFIXES = frozenset({".md", ".mdx", ".rst", ".txt", ".adoc", ".markdown", ".org"})
_BINARY_SUFFIXES = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz", ".jar",
    ".woff", ".woff2", ".ttf", ".otf", ".mp4", ".mp3", ".class", ".so", ".dll", ".exe",
})  # fmt: skip
_EXAMPLE_DIRS = frozenset({"examples", "example", "samples", "sample", "demo", "demos", "docs_src"})
_TEST_DIRS = frozenset({"test", "tests", "__tests__", "spec", "specs", "testing"})


def classify(path: str, head: bytes) -> tuple[str | None, Category]:
    """Return (language, category) for a file, from its path and first bytes."""
    pure = PurePosixPath(path)
    parts = pure.parts[:-1]
    name = pure.name
    suffix = pure.suffix.lower()
    language = LANGUAGES.get(suffix)

    if any(part in _VENDORED_DIRS for part in parts):
        return language, Category.VENDORED
    if suffix in {".parquet", ".arrow"} and not any(p in _GENERATED_DIRS for p in parts):
        # Binary datasets are identified by path. Never parse or count them as source.
        return None, Category.DATA
    if suffix in _BINARY_SUFFIXES or b"\0" in head:
        return None, Category.BINARY
    if (
        any(part in _GENERATED_DIRS for part in parts)
        or name in _LOCK_FILES
        or name.endswith((".min.js", ".min.css", ".map", "_pb2.py", ".pb.go", ".generated.ts"))
    ):
        return language, Category.GENERATED
    if _is_test(pure) or parts[:1] == ("integration",):
        return language, Category.TEST
    # Only a top-level examples folder counts: Java packages such as
    # org/springframework/samples are real source.
    if parts[:1] and parts[0] in _EXAMPLE_DIRS and suffix not in (".md", ".rst", ".adoc"):
        return language, Category.EXAMPLE
    # Exclude source shipped as scaffolding, including complete route modules.
    if parts[:1] in (("templates",), ("template",)) and language in ("javascript", "typescript"):
        return language, Category.EXAMPLE
    if (
        parts[:1] == ("docs",)
        or (
            parts[:1] in (("packages",), ("pkgs",))
            and any(d in {"docs", "playground"} for d in parts[1:])
        )
    ) and language is not None:
        return language, Category.EXAMPLE
    if name.lower() in _CONFIG_NAMES or name.lower().startswith(("dockerfile", "docker-compose")):
        return language, Category.CONFIG
    if parts[:2] == (".github", "workflows") or suffix in _CONFIG_SUFFIXES:
        return language, Category.CONFIG
    if language is not None:
        return language, Category.SOURCE
    if suffix in _DOC_SUFFIXES or name.upper() in {
        "README",
        "LICENSE",
        "LICENCE",
        "NOTICE",
        "AUTHORS",
    }:
        return None, Category.DOCS
    return None, Category.DATA


def _is_test(pure: PurePosixPath) -> bool:
    if any(part in _TEST_DIRS for part in pure.parts[:-1]):
        return True
    if pure.suffix.lower() not in LANGUAGES:
        return False
    stem = pure.stem
    if stem.endswith(("_spec", "_tests", ".tests", ".spec", ".test")):
        return True
    return stem.startswith("test_") or stem.endswith(
        ("_test", ".test", ".spec", "Test", "Tests", "IT")
    )


def build_inventory(repo: Path) -> list[FileInfo]:
    """Inventory every tracked file in `repo` at its current commit."""
    files: list[FileInfo] = []
    for path in git("ls-files", "-z", cwd=repo).split("\0"):
        if not path:
            continue
        full = repo / path
        if full.is_symlink() or not full.is_file():
            continue
        with full.open("rb") as stream:
            head = stream.read(8192)
            language, category = classify(path, head)
            lines = 0
            if category != Category.BINARY and full.suffix.lower() not in {".parquet", ".arrow"}:
                lines = head.count(b"\n")
                last = head
                while chunk := stream.read(65536):
                    lines += chunk.count(b"\n")
                    last = chunk
                if last and not last.endswith(b"\n"):
                    lines += 1
        files.append(FileInfo(path, language, category, lines, full.stat().st_size))
    return files


def language_lines(files: list[FileInfo]) -> Counter[str]:
    """Lines of first-party source and test code per language."""
    totals: Counter[str] = Counter()
    for info in files:
        if info.language and info.category in (Category.SOURCE, Category.TEST):
            totals[info.language] += info.lines
    return totals
