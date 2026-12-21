"""Run source-only regression cases for workspace, call and decision evidence."""

from collections.abc import Callable
from pathlib import Path

import pytest

from plumb.baseline import baseline
from plumb.insights import examples
from plumb.inventory import Category, FileInfo, classify
from plumb.jsimports import project_resolver
from plumb.markdown import render_markdown
from plumb.model import Topic
from plumb.pipeline import analyse_repo
from plumb.views import build_views
from plumb.workspaces import discover
from tests.conftest import RepoBuilder


def inventory(root: Path, files: dict[str, str]) -> list[FileInfo]:
    for name, source in files.items():
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(source, encoding="utf8")
    return [
        FileInfo(name, *classify(name, b""), len(source.splitlines()), len(source))
        for name, source in files.items()
    ]


def test_workspace_route_and_rule(make_repo: Callable[[str], RepoBuilder], tmp_path: Path) -> None:
    repo = make_repo("shop")
    repo.commit(
        {
            "package.json": '{"private":true,"workspaces":["apps/*","packages/*"]}',
            "apps/api/package.json": '{"name":"api","dependencies":{"@store/tax":"workspace:*"}}',
            "apps/api/tsconfig.json": '{"compilerOptions":{"paths":{"@routes/*":["routes/*"]}}}',
            "apps/api/server.ts": "import { checkout } from '@routes/cart';\n"
            "router.post('/cart', checkout);",
            "apps/api/routes/cart.ts": "import { price as total } from '@store/tax';\n"
            "export function checkout(req,res){return res.json(total(req.amount))}",
            "packages/tax/package.json": '{"name":"@store/tax","exports":"./src/index.ts"}',
            "packages/tax/src/index.ts": "export { price } from './price';",
            "packages/tax/src/price.ts": "import { rate } from './rate';\n"
            "export function price(amount){\n"
            "if (amount <= 0) throw new RangeError('secret');\n"
            "return rate(amount);\n"
            "}",
            "packages/tax/src/rate.ts": "export const rate = (amount) => {return amount * 2;}",
        }
    )
    analysis = analyse_repo(str(repo.path), tmp_path)
    assert [(s.name, s.caller) for s in analysis.flows[0].steps] == [
        ("checkout", None),
        ("price", 0),
        ("rate", 1),
    ]
    facts = analysis.facts.facts
    assert any(f.topic == Topic.WORKSPACE and "lists @store/tax" in f.statement for f in facts)
    link = next(f for f in facts if "apps/api imports from packages/tax" in f.statement)
    assert link.evidence[0].kind == "file" and link.evidence[0].start_line == 1
    chain = next(f for f in facts if f.topic == Topic.CALLS)
    assert chain.statement == "checkout → price → rate."
    assert [r.start_line for r in chain.evidence if r.kind == "file"] == [2, 2, 4, 1]
    rules = [f.statement for f in facts if f.topic == Topic.RULES]
    assert "In price, if amount is at most 0, the code raises RangeError." in rules
    assert "rate returns the result of amount * 2." in rules
    assert "secret" not in str(rules)
    report = baseline(analysis.facts, build_views(analysis))
    for label in ("Decisions and calculations", "Workspace packages", "Cross-file calls"):
        assert label in render_markdown(report)


@pytest.mark.parametrize(
    ("manifest", "settings", "member"),
    [
        ("Cargo.toml", '[workspace]\nmembers=["crates/*"]\nexclude=["crates/skip"]', "Cargo.toml"),
        (
            "pyproject.toml",
            '[tool.uv.workspace]\nmembers=["crates/*"]\nexclude=["crates/skip"]',
            "pyproject.toml",
        ),
        ("pnpm-workspace.yaml", "packages:\n  - 'crates/*'\n  - '!crates/skip'", "package.json"),
        ("go.work", "use (\n ./crates/main\n)", "go.mod"),
        (
            "pom.xml",
            "<project><modules><module>crates/main</module></modules></project>",
            "pom.xml",
        ),
    ],
)
def test_workspace_patterns(tmp_path: Path, manifest: str, settings: str, member: str) -> None:
    files = inventory(
        tmp_path,
        {
            manifest: settings,
            "crates/main/" + member: "{}",
            "crates/skip/" + member: "{}",
            "fixtures/crates/main/" + member: "{}",
        },
    )
    ws = discover(tmp_path, files)
    assert list(ws.members) == ["crates/main"]


def test_duplicate_workspace_name(tmp_path: Path) -> None:
    files = inventory(
        tmp_path,
        {
            "package.json": '{"workspaces":["lib/*"]}',
            "lib/a/package.json": '{"name":"same"}',
            "lib/b/package.json": '{"name":"same"}',
            "lib/b/index.js": "export function init(){}",
        },
    )
    assert project_resolver(tmp_path, files).resolve("src.js", "same") is None


@pytest.mark.parametrize(
    "source",
    [
        "import { work } from './worker'; export function run(work){work()}",
        "import { work } from './worker'; export function run(){function nested(){ work() }}",
        "import { work } from './worker'; export function run(){const work=other; work()}",
        "import { work } from './worker'; export function run(){other.work()}",
    ],
)
def test_no_guessing(tmp_path: Path, source: str) -> None:
    files = inventory(tmp_path, {"index.js": source, "worker.js": "export function work(){}"})
    assert not examples(tmp_path, files, project_resolver(tmp_path, files), [], [])[0]


def test_python_and_js(tmp_path: Path) -> None:
    files = inventory(
        tmp_path,
        {
            "orders.py": "from totals import apply as adjust\n"
            "def charge(amount):\n"
            "    return adjust(amount)",
            "totals.py": "def apply(amount):\n"
            "    if amount < 0:\n"
            "        raise ValueError('not copied')\n"
            "    return amount * 3",
            "index.js": "const lib=require('./helpers'); function serve(){ return lib.find() }",
            "helpers.js": "exports.find = function(){return null}",
            "tests/test_limit.py": "def dummy():\n    if val > 3: return 42",
        },
    )
    calls, rules = examples(tmp_path, files, project_resolver(tmp_path, files), [], [])
    assert {m for m, _ in calls} == {"charge → apply.", "serve → find."}
    assert [m for m, _ in rules] == ["In apply, if amount is below 0, the code raises ValueError."]
    assert all(f.category != Category.BINARY for f in files)


def test_multi_root_python(tmp_path: Path) -> None:
    files = inventory(
        tmp_path,
        {
            "api.py": "from core import run\ndef main(): return run()",
            "x/core.py": "def run(): pass",
            "y/core.py": "def run(): pass",
        },
    )
    assert not examples(tmp_path, files, project_resolver(tmp_path, files), [], [])[0]


def test_module_alias_and_scoped_import(tmp_path: Path) -> None:
    files = inventory(
        tmp_path,
        {
            "cost.py": "def fee(): return 2",
            "invoice.py": "import cost as c\ndef total(): return c.fee()\n"
            "def never():\n    from cost import fee\n"
            "def wrong(): return fee()\n",
        },
    )
    calls, _ = examples(tmp_path, files, project_resolver(tmp_path, files), [], [])
    assert [c[0] for c in calls] == ["total → fee."]


def test_go_calls_across_packages(make_repo: Callable[[str], RepoBuilder], tmp_path: Path) -> None:
    repo = make_repo("go-example")
    repo.commit(
        {
            "go.mod": "module sample.test/shop",
            "cart.go": 'package shop\nimport p "sample.test/shop/pay"\nfunc Order(){p.Charge()}',
            "pay/server.go": "package pay\nfunc Charge(){}",
        }
    )
    facts = analyse_repo(str(repo.path), tmp_path).facts
    assert any(f.statement == "Order → Charge." for f in facts.facts)


def test_branch_must_establish_outcome(tmp_path: Path) -> None:
    files = inventory(
        tmp_path, {"order.py": "def price(n):\n    if n < 2:\n        log()\n        return 3"}
    )
    assert not examples(tmp_path, files, project_resolver(tmp_path, files), [], [])[1]


def test_skip_overload_and_name_default_export(tmp_path: Path) -> None:
    files = inventory(
        tmp_path,
        {
            "handler.py": "from dates import convert\ndef serve(): return convert(None)",
            "dates.py": "import typing as t\n@t.overload\ndef convert(x:None)->None: ...\n"
            "@t.overload\ndef convert(x:int)->int: ...\ndef convert(x): return x",
            "entry.js": "const send=require('./sender'); function run(){return send()}",
            "sender.js": "module.exports = async function sendInvoice(){return 1}",
        },
    )
    calls, _ = examples(tmp_path, files, project_resolver(tmp_path, files), [], [])
    assert dict(calls)["serve → convert."][1].start_line == 6
    assert "run → sendInvoice." in dict(calls)


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        (
            {
                "Cargo.toml": '[workspace]\nmembers = ["crates/*"]',
                "crates/one/Cargo.toml": '[package]\nname="one"',
                "crates/one/src/lib.rs": "pub fn one() {}",
            },
            "library",
        ),
        (
            {
                "go.mod": "module example.org/test\ngo 1.22",
                "sub/area.go": "package sub\nfunc Area() int { return 1 }\n",
            },
            "library",
        ),
        (
            {
                "go.mod": "module example.org/test\ngo 1.22",
                "hello.go": 'package main\nimport "github.com/gin-gonic/gin"\nfunc main(){\n'
                ' r := gin.Default()\n if err := r.Run(":3000"); err != nil {panic(err)}\n}\n',
            },
            "service",
        ),
        (
            {
                "package.json": '{"name":"util","main":"./lib/index.js"}',
                "lib/index.js": "module.exports = function helper() {}",
                "benchmarks/server.ts": "import express from 'express';\n"
                "const app = express();\napp.get('/', (req,res)=>res.send('ok'));",
            },
            "library",
        ),
        (
            {
                "package.json": '{"name":"util","main":"./lib/index.js"}',
                "lib/index.js": "module.exports = function helper() {}",
                "server.ts": "import express from 'express';\n"
                "const app = express();\napp.get('/', (req,res)=>res.send('ok'));",
            },
            "service",
        ),
    ],
)
def test_project_roles(
    make_repo: Callable[[str], RepoBuilder], tmp_path: Path, files: dict[str, str], expected: str
) -> None:
    repo = make_repo("roles")
    repo.commit({**files})
    analysis = analyse_repo(str(repo.path), tmp_path)
    assert analysis.facts.kind.value == expected
