from collections.abc import Callable
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from plumb.baseline import baseline
from plumb.contrib import workflow_steps
from plumb.markdown import render_markdown
from plumb.pipeline import analyse_repo
from plumb.server.app import create_app
from plumb.server.config import server_settings
from plumb.server.jobs import JobStore
from plumb.server.worker import run_once
from plumb.verify import check_claim
from plumb.views import build_views
from tests.conftest import RepoBuilder
from tests.test_server import fake_analyse
from tests.test_verify import GIVEN, IDS, claim


def client_for(store: JobStore) -> httpx.Client:
    return TestClient(
        create_app(store, server_settings({"PLUMB_MODEL": "openrouter:x"}), lambda: False)
    )


def test_admission_and_recovery() -> None:
    store = JobStore(":memory:")
    client = client_for(store)
    health = client.get("/api/health").json()
    assert not health["ready"] and not health["server_reports_left_today"]
    jobs = [store.add("o/" + i) for i in "abc"]
    assert [store.position(j) for j in jobs] == [1, 2, 3]
    run_once(store, fake_analyse)
    assert store.add("o/a", refresh=True).id != jobs[0].id
    j = store.claim()
    assert j
    store.checkpoint(j, "1234567", "{}", "")
    store.interrupt(j, "timeout")
    recovered = store.get(j.id)
    assert recovered and recovered.facts and recovered.note and not recovered.error


def test_direct_report(make_repo: Callable[[str], RepoBuilder], tmp_path: Path) -> None:
    repo = make_repo("example")
    repo.commit(
        {
            "app.py": (
                "from fastapi import FastAPI\napp=FastAPI()\n@app.get('/')\ndef main(): pass\n"
            ),
            "tests/test_app.py": "import app\n",
        }
    )
    analysis = analyse_repo(str(repo.path), tmp_path, window_days=7)
    views = build_views(analysis)
    result = baseline(analysis.facts, views)
    assert views.history_days == 7 and views.tests and views.routes
    assert result.mode == "analysis" and result.sections
    assert "## Sources" in render_markdown(result)
    store = JobStore(":memory:")
    job = store.add("o/a")
    store.finish(
        job.id,
        analysis.checkout.commit,
        analysis.facts.model_dump_json(),
        views=views.model_dump_json(),
    )
    response = client_for(store).get(f"/api/jobs/{job.id}/analysis")
    assert response.json()["mode"] == "analysis"


def test_qualified_claims_and_working_directory() -> None:
    for assertion in [
        "It never uses PostgreSQL.",
        "PostgreSQL is required.",
        "PostgreSQL depends on Compose.",
    ]:
        assert not check_claim(claim(assertion, "f1"), GIVEN, IDS).ok
    workflow = """
defaults:
  run:
    working-directory: root
jobs:
  test:
    defaults:
      run:
        working-directory: core
    steps:
      - run: pytest
      - run: npm test
        working-directory: web
"""
    assert [s.directory for s in workflow_steps("ci.yml", workflow)] == ["core", "web"]


def test_express_handler_and_named_export(
    make_repo: Callable[[str], RepoBuilder], tmp_path: Path
) -> None:
    repo = make_repo("js")
    repo.commit(
        {
            "app.ts": "import { load as fetchOne } from './store';\n"
            "router.get('/items', async (req,res)=>res.json(await fetchOne()));",
            "store.ts": "export async function load(){ return []; }",
        }
    )
    a = analyse_repo(str(repo.path), tmp_path)
    assert [s.path for s in a.flows[0].steps] == ["app.ts", "store.ts"]


def test_go_support(make_repo: Callable[[str], RepoBuilder], tmp_path: Path) -> None:
    repo = make_repo("go")
    repo.commit(
        {
            "go.mod": "module example.org/shop\n",
            "cmd/main.go": 'package main\nimport lib "example.org/shop/catalog"\n'
            "func main(){ lib.List() }\n",
            "catalog/catalog.go": "package catalog\nfunc List() {}\n",
        }
    )
    a = analyse_repo(str(repo.path), tmp_path)
    assert a.entry_points[0].name == "main"
    assert a.edges[0].target == "catalog/catalog.go"


def test_limits_and_local_edits(make_repo: Callable[[str], RepoBuilder], tmp_path: Path) -> None:
    import pytest

    from plumb.source import Limits, SourceError

    repo = make_repo("budget")
    sha = repo.commit({"main.py": "print(123)\n", "large.py": "# large\n" * 60})
    repo.write({"main.py": "print(456)\n"})
    a = analyse_repo(str(repo.path), tmp_path, limits=Limits(max_file_bytes=40))
    assert a.oversized == 1 and a.checkout.dirty and a.facts.repo.owner == "local"
    assert any("omitted" in gap.title for gap in build_views(a).gaps)
    with pytest.raises(SourceError, match="local edits"):
        analyse_repo(str(repo.path), tmp_path, commit=sha)
