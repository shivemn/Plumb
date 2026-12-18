from collections.abc import Callable
from pathlib import Path

from plumb.model import RepoKind
from plumb.pipeline import analyse_repo
from plumb.system import Role
from tests.conftest import RepoBuilder


def test_generator_templates_are_not_live(
    make_repo: Callable[[str], RepoBuilder], tmp_path: Path
) -> None:
    repo = make_repo("tool")
    repo.commit(
        {
            "package.json": '{"bin":{"create":"./main.js"}}',
            "templates/routes/new.js": "router.get('/items', getItems);",
            "main.js": "console.log('generate');",
        }
    )
    result = analyse_repo(str(repo.path), tmp_path)
    assert result.decision.kind == RepoKind.CLI
    assert not any("/items" in e.name for e in result.entry_points)


def test_readme_and_sqlite(make_repo: Callable[[str], RepoBuilder], tmp_path: Path) -> None:
    repo = make_repo("example")
    repo.commit({"README": "Hello world"})
    assert analyse_repo(str(repo.path), tmp_path).decision.kind == RepoKind.DOCS
    repo.commit(
        {"package.json": '{"dependencies":{"sqlite3":"^5.0.0"}}', "src/db.js": "require('sqlite3')"}
    )
    result = analyse_repo(str(repo.path), tmp_path)
    assert {part.name for part in result.system.of(Role.STORE)} == {"SQLite"}


def test_tiny_commonjs_exports(make_repo: Callable[[str], RepoBuilder], tmp_path: Path) -> None:
    repo = make_repo("mini")
    repo.commit(
        {
            "package.json": '{"name":"mini"}',
            "index.js": "exports.lookup = find\nfunction find(key) {}\n"
            "module.exports.values = {}\nexports._hidden = 1\n",
        }
    )
    result = analyse_repo(str(repo.path), tmp_path)
    assert result.decision.kind == RepoKind.LIBRARY
    assert result.api and [(item.name, item.line) for item in result.api.names] == [
        ("lookup", 2),
        ("values", 3),
    ]
    repo.commit({"package.json": '{"name":"mini","private":true}'})
    assert analyse_repo(str(repo.path), tmp_path).decision.kind == RepoKind.SMALL
