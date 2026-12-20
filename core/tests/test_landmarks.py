"""End-to-end reading guides and conservative fallback coverage."""

from collections.abc import Callable
from pathlib import Path

import pytest

from plumb.baseline import baseline
from plumb.inventory import Category, FileInfo, classify
from plumb.landmarks import landmarks
from plumb.markdown import render_markdown
from plumb.model import FileEvidence, RepoKind
from plumb.pipeline import analyse_repo
from plumb.views import build_views
from tests.conftest import RepoBuilder


@pytest.mark.parametrize(
    ("path", "language"),
    [
        ("main.zig", "zig"),
        ("lib/app.ex", "elixir"),
        ("src/Main.hs", "haskell"),
        ("lib/app.fs", "fsharp"),
        ("chain.sol", "solidity"),
        ("infra/main.tf", "terraform"),
        ("src/client.graphql", "graphql"),
        ("model.cu", "cuda"),
        ("tool.cts", "typescript"),
        ("model.f90", "fortran"),
        ("main.erl", "erlang"),
        ("app.gd", "gdscript"),
    ],
)
def test_language_inventory(path: str, language: str) -> None:
    assert classify(path, b"") == (language, Category.SOURCE)
    assert classify("vendor/" + path, b"")[1] == Category.VENDORED
    assert classify("tests/" + path, b"")[1] == Category.TEST


@pytest.mark.parametrize(
    ("files", "kind", "expected"),
    [
        (
            {"README.md": "# Guide\n```\n## Testing\n```\n## Installation\n", "manual.mdx": "# Hi"},
            RepoKind.DOCS,
            "Installation",
        ),
        (
            {"data/observations.csv": "date,count\n", "README.md": "# Annual survey"},
            RepoKind.DATA,
            "Inspect data files",
        ),
        (
            {
                "README.md": "# Illustrated guide\n## Usage\n",
                "images/logo.SVG": "<svg/>",
                "images/badge.ai": "artwork",
                "manual.sketch": "illustrations",
            },
            RepoKind.DOCS,
            "Usage",
        ),
        (
            {"Cargo.toml": '[package]\nname="demo"', "src/lib.rs": "pub fn hello() {}"},
            RepoKind.LIBRARY,
            "src/lib.rs",
        ),
        ({"README.md": "# Code", "app.weird": "main()"}, RepoKind.UNKNOWN, "README"),
        ({"index.html": "<h1>Title</h1>", "style.css": "h1 {}"}, RepoKind.WEBSITE, "index.html"),
        (
            {"src/main.zig": "pub fn main() void {}", "build.zig": "// build"},
            RepoKind.SMALL,
            "Zig build settings",
        ),
    ],
)
def test_complete_guide(
    make_repo: Callable[[str], RepoBuilder],
    tmp_path: Path,
    files: dict[str, str | bytes],
    kind: RepoKind,
    expected: str,
) -> None:
    repo = make_repo("tour")
    repo.commit(files)
    analysis = analyse_repo(str(repo.path), tmp_path / "work")
    report = baseline(analysis.facts, build_views(analysis))
    assert report.kind == kind
    section = next(s for s in report.sections if s.id == "tour")
    assert expected in render_markdown(report)
    sources = {f.id: f for f in report.facts}
    for claim in section.claims:
        assert "Testing" not in claim.text
        for ref in sources[claim.fact_ids[0]].evidence:
            assert isinstance(ref, FileEvidence) and ref.path in files
            if "Installation" in claim.text:
                assert ref.start_line == ref.end_line == 5


def test_manifest_evidence_is_bounded_and_not_executable(tmp_path: Path) -> None:
    content = {
        "package.json": '{"scripts":{"test":"never-copy-this"},"dependencies":{"react":"19"}}',
        "sub/Cargo.toml": '[package]\nname="utils"\n[dependencies]\nserde="1"\n',
        "sub/pyproject.toml": '[project]\nname="hello"\ndependencies=["requests>=2.0"]',
        "other/package.json": '{"scripts":[]',
        "lib/package.json": '["not an object"]',
        "vendor/package.json": '{"name":"untrusted"}',
    }
    files: list[FileInfo] = []
    for path, body in content.items():
        target = tmp_path / path
        target.parent.mkdir(exist_ok=True)
        target.write_text(body, encoding="utf-8")
        files.append(FileInfo(path, *classify(path, b""), 1, len(body)))
    text = " ".join(s for s, _ in landmarks(tmp_path, files))
    for good in ("test", "react", "serde", "utils", "requests"):
        assert good in text
    assert "never-copy-this" not in text and "untrusted" not in text


def test_readme_description_is_attributed_and_fenced_text_skipped(tmp_path: Path) -> None:
    path = tmp_path / "README.md"
    path.write_text(
        "# Demo\n```md\nThis is an example that should be ignored.\n```\n"
        "Demo helps developers visualize changes to their projects.\n"
        "## Usage\nThis is a second sentence that should be skipped.",
        encoding="utf-8",
    )
    items = list(landmarks(tmp_path, [FileInfo(path.name, None, Category.DOCS, 7, 200)]))
    quote = next(item for item in items if item[0].startswith("The README says"))
    assert "Demo helps" in quote[0] and quote[1][0].start_line == 5
    assert not any("ignored" in item[0] or "skipped" in item[0] for item in items)


def test_binary_dataset_uses_path_only() -> None:
    assert classify("data/metrics.parquet", b"PAR1\x00") == (None, Category.DATA)
    assert classify("vendor/metrics.parquet", b"PAR1\x00")[1] == Category.VENDORED
