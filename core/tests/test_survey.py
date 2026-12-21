"""Cross-ecosystem regressions from the public repository survey."""

from collections.abc import Callable
from pathlib import Path

import pytest

from plumb.inventory import Category, classify
from plumb.model import RepoKind
from plumb.pipeline import analyse_repo
from plumb.publicapi import summary_line
from plumb.writer.plan import plan_overview
from tests.conftest import RepoBuilder


def test_go_package_and_docs(make_repo: Callable[[str], RepoBuilder], tmp_path: Path) -> None:
    repo = make_repo("kit")
    repo.commit(
        {
            "go.mod": "module example.com/kit",
            "kit.go": "package kit\n// New opens a connection.\nfunc "
            "New(addr string) {}\nfunc hidden() {}",
            "cmd/main.go": "package main\nfunc main() {}",
            "kit_test.go": "package kit\nfunc TestNew() {}",
            "README.md": "# Kit\n\nKit is a **network** library "
            "for\n[Go](https://go.dev) applications.\n",
        }
    )
    result = analyse_repo(str(repo.path), tmp_path)
    assert result.decision.kind == RepoKind.LIBRARY and result.api
    assert [n.name for n in result.api.names] == ["New"]
    fn = result.api.names[0]
    assert (
        fn.signature == "addr string" and fn.line == 3 and fn.summary == "New opens a connection."
    )
    purpose = plan_overview(result.facts).facts[0]
    assert purpose.statement == "The README says “Kit is a network library for Go applications.”"
    assert purpose.evidence[0].kind == "file"
    assert (purpose.evidence[0].start_line, purpose.evidence[0].end_line) == (3, 4)


@pytest.mark.parametrize(
    ("files", "kind"),
    [
        (
            {
                "main.go": 'package main\nimport "flag"\nfunc main(){flag.Parse()}',
                "go.mod": "module app",
                "Dockerfile": "FROM scratch",
            },
            RepoKind.CLI,
        ),
        ({"Cargo.toml": '[dependencies]\nclap="4"', "src/main.rs": "fn main() {}"}, RepoKind.CLI),
        (
            {"composer.json": '{"autoload":{"psr-4":{}}}', "src/Zip.php": "<?php class Zip {}"},
            RepoKind.LIBRARY,
        ),
        (
            {"CMakeLists.txt": "add_library(x STATIC x.cpp)", "x.cpp": "void x() {}"},
            RepoKind.LIBRARY,
        ),
        ({"CMakeLists.txt": "add_executable(x x.cpp)", "x.cpp": "int main() {}"}, RepoKind.SMALL),
        (
            {
                "src/main.ts": "const app = await NestFactory.create(AppModule); "
                "await app.listen(3000)"
            },
            RepoKind.SERVICE,
        ),
        (
            {
                "package.json": '{"exports":"./index.js","devDependencies":{"vite":"1"}}',
                "index.js": "export const x = 3",
            },
            RepoKind.LIBRARY,
        ),
    ],
)
def test_project_signals(
    make_repo: Callable[[str], RepoBuilder],
    tmp_path: Path,
    files: dict[str, str | bytes],
    kind: RepoKind,
) -> None:
    repo = make_repo("signals")
    repo.commit(files)
    assert analyse_repo(str(repo.path), tmp_path).decision.kind == kind


def test_package_scope(make_repo: Callable[[str], RepoBuilder], tmp_path: Path) -> None:
    repo = make_repo("scope")
    repo.commit(
        {
            "package.json": '{"description":"A tiny image viewer for the terminal."}',
            "tools/package.json": '{"description":"A different tool only used for tests."}',
            "nested/README.md": "The wrong package is described here.",
            "index.js": "export default {}",
        }
    )
    facts = analyse_repo(str(repo.path), tmp_path).facts
    task = plan_overview(facts)
    assert "A tiny image viewer" in task.prompt
    assert "different tool" not in task.prompt and "wrong package" not in task.prompt
    assert (
        task.facts[0].evidence[0].kind == "file"
        and task.facts[0].evidence[0].path == "package.json"
    )


def test_auxiliary_sources_and_explicit_return() -> None:
    assert classify("packages/docs/app/api/route.ts", b"")[1] == Category.EXAMPLE
    assert classify("pkgs/dev/playground/src/server.ts", b"")[1] == Category.EXAMPLE
    assert classify("integration/server.js", b"")[1] == Category.TEST
    assert classify("server.js", b"")[1] == Category.SOURCE
    assert (
        summary_line("Decode text or bytes. The result is\nbytes.")
        == "Decode text or bytes. The result is bytes."
    )


def test_auxiliary_group_and_export_comments(
    make_repo: Callable[[str], RepoBuilder], tmp_path: Path
) -> None:
    repo = make_repo("tools")
    repo.commit(
        {
            "package.json": '{"exports":"./index.js","bin":{"tool":"bin.js"}}',
            "index.js": "const run=1; export { /* primary */ run };",
            "other.py": "from utilities import group\n@group()\ndef render(): pass",
        }
    )
    result = analyse_repo(str(repo.path), tmp_path)
    assert result.decision.kind == RepoKind.LIBRARY
    assert result.api and [item.name for item in result.api.names] == ["run"]
    assert not any(e.name == "render" for e in result.entry_points)


def test_handbook_with_maintenance_scripts(
    make_repo: Callable[[str], RepoBuilder], tmp_path: Path
) -> None:
    repo = make_repo("catalog")
    repo.commit(
        {
            "README.md": "This catalog is maintained by us. It includes a list of libraries.\n"
            + "- package\n" * 250,
            "scripts/validate.py": "if __name__ == '__main__': print('ok')",
        }
    )
    result = analyse_repo(str(repo.path), tmp_path)
    assert result.decision.kind == RepoKind.DOCS
    prompt = plan_overview(result.facts).prompt
    assert "list of libraries" in prompt and "run as a script" not in prompt
