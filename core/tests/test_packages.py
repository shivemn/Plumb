"""Version inventory regression tests. Fixtures are data only."""

from collections.abc import Callable
from pathlib import Path

import pytest

from plumb.inventory import FileInfo, classify
from plumb.packages import package_inventory
from plumb.pipeline import analyse_repo
from plumb.views import build_views
from tests.conftest import RepoBuilder


def files(root: Path, entries: dict[str, str]) -> list[FileInfo]:
    items: list[FileInfo] = []
    for path, text in entries.items():
        dest = root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf8")
        items.append(FileInfo(path, *classify(path, b""), len(text.splitlines()), len(text)))
    return items


def test_locks_and_scopes(tmp_path: Path) -> None:
    inventory = package_inventory(
        tmp_path,
        files(
            tmp_path,
            {
                "package.json": '{"dependencies":{"top":"^2.0.0","other":"1.0.0","x":"file:."}}',
                "package-lock.json": '{"packages":{"":{"version":"1.1.1"},'
                '"node_modules/top":{"version":"2.0.2"},'
                '"node_modules/top/node_modules/@lib/sub":{"version":"1.4.0"},'
                '"node_modules/other/node_modules/@lib/sub":{"version":"2.0.0"},'
                '"node_modules/local":{"link":true},"node_modules/fork":{"version":"3.4.5",'
                '"resolved":"https://private.invalid/tarball"}}}',
                "fixtures/requirements.txt": "fixture==1.0",
                "apps/requirements.txt": "Django>=3\nFoo_Bar[extra]==1.2.3 ; python_version>'3.10'",
                "packages/x/package-lock.json": '{"dependencies":{"top":{"version":"2.3.4"}}}',
                "bad/package-lock.json": "{",
            },
        ),
    )
    assert {(p.ecosystem, p.name, p.version) for p in inventory.pins} == {
        ("npm", "top", "2.0.2"),
        ("npm", "top", "2.3.4"),
        ("npm", "@lib/sub", "1.4.0"),
        ("npm", "@lib/sub", "2.0.0"),
        ("npm", "other", "1.0.0"),
        ("PyPI", "foo-bar", "1.2.3"),
    }
    assert inventory.unresolved == 4
    assert inventory.skipped == 1
    assert "private.invalid" not in inventory.model_dump_json()


@pytest.mark.parametrize(
    ("path", "body", "name", "version"),
    [
        (
            "Cargo.lock",
            '[[package]]\nname="demo"\nversion="0.2.0"\n'
            'source="registry+https://github.com/rust-lang/crates.io-index"',
            "demo",
            "0.2.0",
        ),
        ("Pipfile.lock", '{"default":{"Demo":{"version":"==1.2.0"}}}', "demo", "1.2.0"),
        ("poetry.lock", '[[package]]\nname="Demo"\nversion="1.2"', "demo", "1.2"),
        (
            "uv.lock",
            '[[package]]\nname="Demo"\nversion="1.3"\nsource={registry="https://pypi.org/simple"}',
            "demo",
            "1.3",
        ),
        ("pyproject.toml", '[project]\ndependencies=["Demo==1.4","other~=3.0"]', "demo", "1.4"),
        (
            "composer.lock",
            '{"packages":[{"name":"foo/demo","version":"v1.2.3"}]}',
            "foo/demo",
            "1.2.3",
        ),
        (
            "packages.lock.json",
            '{"dependencies":{"net8.0":{"Demo":{"resolved":"2.0.0"}}}}',
            "Demo",
            "2.0.0",
        ),
        ("Gemfile.lock", "GEM\n  specs:\n    demo (1.0.3)\n", "demo", "1.0.3"),
        (
            "pnpm-lock.yaml",
            "packages:\n  '@demo/a@1.0.0': {}\nsnapshots:\n  other@2.0.0: {}",
            "@demo/a",
            "1.0.0",
        ),
        ("yarn.lock", '"@demo/a@^1":\n  version "1.2.3"\n', "@demo/a", "1.2.3"),
        (
            "go.mod",
            "module test\nrequire (\n foo.org/bar v1.0.0\n foo.org/x v2.0.0\n)\n"
            "replace foo.org/x => ../x",
            "foo.org/bar",
            "1.0.0",
        ),
        ("gradle.lockfile", "demo:Foo:1.2.3=runtimeClasspath", "demo:Foo", "1.2.3"),
        (
            "pom.xml",
            "<project><dependencies><dependency><groupId>org</groupId>"
            "<artifactId>Foo</artifactId><version>1.4.0</version>"
            "</dependency></dependencies></project>",
            "org:Foo",
            "1.4.0",
        ),
    ],
)
def test_formats(tmp_path: Path, path: str, body: str, name: str, version: str) -> None:
    inventory = package_inventory(tmp_path, files(tmp_path, {path: body}))
    assert [(pin.name, pin.version, pin.path) for pin in inventory.pins] == [(name, version, path)]


def test_no_guessing(tmp_path: Path) -> None:
    inventory = package_inventory(
        tmp_path,
        files(
            tmp_path,
            {
                "Cargo.toml": '[dependencies]\ndemo="1.0.0"',
                "go.sum": "foo.org/module v1.0.0 sha256:",
                "pyproject.toml": "[project]\ndependencies = ['other>=2']",
                "uv.lock": '[[package]]\nname="local"\nversion="1"\nsource={editable="."}',
                "package.json": '{"dependencies":{"a1":"1.2","a":"workspace:*","b":"npm:test@1"}}',
                "poetry.lock": "bad toml",
            },
        ),
    )
    assert not inventory.pins
    assert inventory.unresolved >= 5


def test_pin_budget(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("plumb.packages.MAX_PINS", 1)
    inv = package_inventory(tmp_path, files(tmp_path, {"requirements.txt": "a==1\nb==2"}))
    assert inv.truncated and len(inv.pins) == 1


def test_in_report(make_repo: Callable[[str], RepoBuilder], tmp_path: Path) -> None:
    repo = make_repo("versions")
    repo.commit({"requirements.txt": "example==1.2.3\n"})
    analysis = analyse_repo(str(repo.path), tmp_path)
    packages = build_views(analysis).packages
    assert packages and packages.pins[0].version == "1.2.3"
    assert not packages.pins[0].locked
    assert "example==1.2.3" not in analysis.facts.model_dump_json()
