"""Test usage evidence with synthetic packages and no package installation or API calls."""

from collections.abc import Callable
from pathlib import Path

import pytest

from plumb.model import PackageInventory
from plumb.pipeline import analyse_repo
from plumb.views import build_views
from tests.conftest import RepoBuilder


@pytest.fixture
def analyze(
    make_repo: Callable[[str], RepoBuilder], tmp_path: Path
) -> Callable[[dict[str, str]], PackageInventory]:
    def run(files: dict[str, str]) -> PackageInventory:
        repo = make_repo("usage")
        repo.commit({**files})
        analysis = analyse_repo(str(repo.path), tmp_path)
        inventory = build_views(analysis).packages
        assert inventory and inventory.scanned is not None
        return inventory

    return run


def test_python_chain(analyze: Callable[[dict[str, str]], PackageInventory]) -> None:
    inv = analyze(
        {
            "requirements.txt": "demo-sdk==1.2.3\npyyaml==6.0.1",
            "start.py": "from worker import load\ndef launch():\n    return load()\n"
            "def main(): return launch()\n",
            "worker.py": "from adapter import read as fetch\ndef load():\n    return fetch()\n",
            "adapter.py": "\nfrom demo_sdk import client as tool\nimport yaml\n"
            "def read():\n    return tool.get()\n",
            "ignored.py": "# import yaml\nvalue = 'yaml.load()'\n",
        }
    )
    trace, unused = inv.traces
    assert trace.declaration and trace.declaration.path == "requirements.txt"
    assert trace.name == "demo-sdk" and not trace.ambiguous
    assert trace.sites[0].imported.line == 2
    assert [(s.path, s.name, s.line) for s in trace.sites[0].steps] == [
        ("start.py", "main", 4),
        ("start.py", "launch", 3),
        ("worker.py", "load", 3),
        ("adapter.py", "read", 4),
        ("adapter.py", "tool.get", 5),
    ]
    assert unused.name == "pyyaml" and len(unused.sites) == 1
    assert unused.sites[0].steps == []


def test_js_scope_and_ambiguity(analyze: Callable[[dict[str, str]], PackageInventory]) -> None:
    inv = analyze(
        {
            "package-lock.json": '{"packages":{"node_modules/@org/tool":{"version":"1.0.0"},'
            '"node_modules/wrapper":{"version":"1.2.3","dependencies":{"@org/tool":"^2"}},'
            '"node_modules/wrapper/node_modules/@org/tool":{"version":"2.0.0"}}}',
            "package.json": '{"dependencies":{"@org/tool":"^1"}}',
            "start.ts": "import {run} from './lib';\nexport function main(){return run()}",
            "lib.ts": "import {get as find} from '@org/tool/client';\n"
            "export function run(){return find(3)}\nfunction skip(find){return find(7)}",
            "more.js": "const {parse: read} = require('@org/tool');\nread(input);",
            "types.ts": "import type {A} from '@org/tool';\nimport {type B} from '@org/tool';",
            "apps/other/package.json": '{"dependencies":{"@org/tool":"3.0.0"}}',
            "apps/other/src/file.js": "import * as helper from '@org/tool';\nhelper.render();",
        }
    )
    outer, inner = inv.traces
    assert outer.ambiguous and not inner.ambiguous
    assert len(outer.sites) == 2 and len(inner.sites) == 1
    assert inner.manifests == ["apps/other/package.json"]
    assert inner.sites[0].steps[-1].name == "helper.render"
    assert {s.symbol for s in outer.sites} == {"@org/tool/client.get", "@org/tool.parse"}
    assert any([s.name for s in site.steps] == ["main", "run", "find"] for site in outer.sites)
    assert {s.steps[-1].name for s in outer.sites} == {"read", "find"}
    assert next(p for p in inv.pins if p.name == "@org/tool").parents == ["wrapper"]


def test_local_and_shadowed(analyze: Callable[[dict[str, str]], PackageInventory]) -> None:
    inv = analyze(
        {
            "requirements.txt": "client==1.2.3\nother==1.1.1",
            "client.py": "def get(): return 0",
            "service.py": "import client\nimport other as ext\n"
            "def f(ext):\n    client.get()\n    return ext.get()\n",
            "also.py": "import other as lib\nlib = None\nlib.foo()",
        }
    )
    local, external = inv.traces
    assert local.name == "client" and local.declaration and not local.sites
    assert external.name == "other" and len(external.sites) == 2
    assert all(not s.steps for s in external.sites)


def test_go_alias(analyze: Callable[[dict[str, str]], PackageInventory]) -> None:
    inv = analyze(
        {
            "go.mod": "module sample.org/example\ngo 1.23\nrequire example.org/client v1.2.3\n",
            "main.go": 'package main\nimport api "example.org/client/http"\n'
            "func main() {api.Fetch()}\nfunc ignore(api string){ api.Fetch() }\n",
        }
    )
    assert [s.name for s in inv.traces[0].sites[0].steps] == ["main", "api.Fetch"]
    assert len(inv.traces[0].sites) == 1


def test_parent_only(analyze: Callable[[dict[str, str]], PackageInventory]) -> None:
    inv = analyze(
        {
            "uv.lock": '[[package]]\nname="group"\nversion="1.0"\n'
            'source={registry="https://pypi.org/simple"}\ndependencies=[{name="nested"}]\n'
            '[[package]]\nname="nested"\nversion="1.0"\nsource={registry="https://pypi.org/simple"}\n',
            "main.py": "import group\ngroup.run()",
        }
    )
    assert inv.pins[1].parents == ["group"]
    assert [t.name for t in inv.traces] == ["group"]


def test_same_file_and_cycle(analyze: Callable[[dict[str, str]], PackageInventory]) -> None:
    inventory = analyze(
        {
            "requirements.txt": "demo==2.0.0",
            "source.py": "import demo\ndef run():\n    return build()\n"
            "def build():\n    return demo.parse(run())\n",
        }
    )
    trace = inventory.traces[0]
    assert [s.name for s in trace.sites[0].steps] == ["run", "build", "demo.parse"]


def test_more_languages(analyze: Callable[[dict[str, str]], PackageInventory]) -> None:
    inv = analyze(
        {
            "gradle.lockfile": "com.google.code.gson:gson:1.2.3=runtimeClasspath",
            "src/Main.java": "import com.google.gson.Gson;\n"
            "class Main { void run(){ Gson json = new Gson(); json.fromJson(data); }\n"
            'void skip(Gson other){ String text="json.ignore()"; } }',
            "packages.lock.json": '{"dependencies":{"net8.0":{"Demo.Json":{"resolved":"2.0.0"}}}}',
            "src/Program.cs": "using Demo.Json;\n"
            "class App { void Run(){ Console.WriteLine(1); Codec.Parse(input); } }",
            "Cargo.toml": '[dependencies]\nexample-lib = "=1.2.3"',
            "src/lib.rs": "use example_lib::{io::read as parse, Client};\n"
            "fn start(){run();}\nfn run(){parse(); let c=Client::new(); c.send(); }\n"
            "fn skip(){let parse=local; parse();} // parse()",
            "composer.lock": '{"packages":[{"name":"team/tools","version":"1.2.3",'
            '"autoload":{"psr-4":{"Vendor\\\\Sdk\\\\":"src/"}}}]}',
            "src/Run.php": "<?php use Vendor\\Sdk\\Client as Api;\n"
            "function run(){ Api::send(); $c=new Api(); $c->read(); }",
            "Gemfile.lock": "GEM\n  specs:\n    demo_sdk (1.2.3)\n",
            "src/run.rb": "require 'demo_sdk'\ndef run\n DemoSdk::Client.read(input)\nend\n"
            "# DemoSdk.ignored()\n",
        }
    )
    calls = {t.ecosystem: {s.symbol for s in t.sites if s.steps} for t in inv.traces}
    assert calls == {
        "Maven": {"com.google.gson.Gson.new", "com.google.gson.Gson.fromJson"},
        "NuGet": {"Demo.Json.Codec.Parse"},
        "crates.io": {"example_lib.io.read", "example_lib.Client.new", "example_lib.Client.send"},
        "Packagist": {"Vendor.Sdk.Client.send", "Vendor.Sdk.Client.new", "Vendor.Sdk.Client.read"},
        "RubyGems": {"DemoSdk.Client.read"},
    }
    cs = next(t for t in inv.traces if t.ecosystem == "NuGet")
    assert cs.sites[0].inferred
    rust = next(t for t in inv.traces if t.ecosystem == "crates.io")
    assert len(rust.sites) == 3
    assert [s.name for s in rust.sites[0].steps] == ["start", "run", "parse"]


def test_aliases_and_local_symbols(analyze: Callable[[dict[str, str]], PackageInventory]) -> None:
    inv = analyze(
        {
            "gradle.lockfile": "org.demo:tools:1.2.3=runtimeClasspath",
            "Main.java": "import static org.demo.tools.Api.parse;\nclass A{ void run(){parse();}}",
            "packages.lock.json": '{"dependencies":{"net8.0":{"Demo.Json":{"resolved":"2.0.0"}}}}',
            "Program.cs": "using D = Demo.Json.Parser;\nclass Main{ void Run(){D.Load();} }",
            "Cargo.toml": '[dependencies]\ndemo = "=1.2.3"',
            "src/main.rs": "fn main(){demo::parse();} // demo::ignore()",
            "requirements.txt": "demo==1.2.3",
            "src/main.py": "from demo.io import load as parse\nparse()",
            "go.mod": "module sample.org/example\ngo 1.23\nrequire example.org/client v1.2.3\n",
            "main.go": 'package main\nimport api "example.org/client/http"\nfunc f(){api.Load()}',
            "Gemfile.lock": "GEM\n  specs:\n    demo (1.2.3)\n",
            "lib/app.rb": "require 'demo'\nclass Demo\nend\nDemo.load()",
        }
    )
    calls = {t.ecosystem: [s.symbol for s in t.sites if s.steps] for t in inv.traces}
    assert calls == {
        "Maven": ["org.demo.tools.Api.parse"],
        "NuGet": ["Demo.Json.Parser.Load"],
        "crates.io": ["demo.parse"],
        "PyPI": ["demo.io.load"],
        "Go": ["example.org/client/http.Load"],
        "RubyGems": [],
    }
