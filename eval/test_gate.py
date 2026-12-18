"""Exercise the evaluation exit status without network or result-file changes."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import run

from plumb.entrypoints import EntryKind
from plumb.source import SourceError


@pytest.mark.parametrize("case", ["unavailable", "missing", "module", "route", "match"])
def test_gate(case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(run, "EVAL", tmp_path)
    (tmp_path / "repos.toml").write_text('[[repo]]\nurl="o/demo"\ncommit="abcdef1"')
    answers = tmp_path / "answers"
    answers.mkdir()
    if case != "missing":
        (answers / "demo.toml").write_text(
            '[[modules]]\npath="app"\n[expect]\nkind="service"\nhttp_routes=1\n'
            'routes=["GET /live"]\nstores=[]'
        )
    result = SimpleNamespace(
        facts=SimpleNamespace(facts=[], model_dump_json=lambda **kw: "{}"),
        edges=[],
        decision=SimpleNamespace(kind=SimpleNamespace(value="service")),
        entry_points=[
            SimpleNamespace(
                kind=EntryKind.HTTP, name="GET /other" if case == "route" else "GET /live"
            )
        ],
        system=SimpleNamespace(of=lambda role: []),
        migrations=[] if case == "module" else [SimpleNamespace(folder="app")],
    )
    failure = SourceError("unavailable") if case == "unavailable" else None
    with patch.object(run, "analyse_repo", return_value=result, side_effect=failure):
        assert run.main() == (0 if case == "match" else 1)
