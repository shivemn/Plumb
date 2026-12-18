"""Run Plumb's analysis on every evaluation repo and score it against the answer keys.

    cd core
    uv run python ../eval/run.py

Each repo is cloned (without old file contents) at its pinned commit, and
its facts are written to eval/results/. Each repo with an answer key is
scored on:

- kind: whether the detected repo kind matches the key
- modules: the share of the key's modules that show up as a component in
  the dependency graph
- routes: HTTP routes found against the number in the key
- stores: databases, caches and queues found against the key's list, with
  extra and missing names spelled out

It exits with 1 if any check fails, so CI can run it.
"""

from __future__ import annotations

import sys
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from plumb.entrypoints import EntryKind
from plumb.graph import component_of
from plumb.pipeline import analyse_repo
from plumb.source import SourceError
from plumb.system import Role

EVAL = Path(__file__).resolve().parent
RESULTS = EVAL / "results"
WORKDIR = Path.home() / ".plumb" / "repos"


@dataclass
class Score:
    """Totals across all repos, for the summary line."""

    checks: int = 0
    passed: int = 0
    notes: list[str] = field(default_factory=list[str])

    def check(self, ok: bool) -> str:
        self.checks += 1
        self.passed += ok
        return "yes" if ok else "**no**"


def main() -> int:
    repos = tomllib.loads((EVAL / "repos.toml").read_text(encoding="utf-8"))["repo"]
    RESULTS.mkdir(exist_ok=True)
    score = Score()
    held_out = Score()
    if not repos:
        print("No evaluation repositories configured.", file=sys.stderr)
        return 1
    incomplete = 0
    rows: list[str] = []
    for entry in repos:
        name = entry["url"].rstrip("/").split("/")[-1]
        started = time.monotonic()
        try:
            analysis = analyse_repo(entry["url"], WORKDIR, commit=entry["commit"])
        except SourceError as error:
            incomplete += 1
            rows.append(f"| {name} | failed: {error} | | | | | |")
            continue
        facts, edges, decision = analysis.facts, analysis.edges, analysis.decision
        entry_points, system, migrations = (
            analysis.entry_points,
            analysis.system,
            analysis.migrations,
        )
        (RESULTS / f"{name}.facts.json").write_text(
            facts.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )

        key = _answer_key(name)
        expect = cast("dict[str, object]", key.get("expect", {}))
        components = {component_of(e.source) for e in edges}
        components |= {component_of(e.target) for e in edges}
        components |= {m.folder for m in migrations}
        routes = sum(1 for e in entry_points if e.kind is EntryKind.HTTP)
        stores = sorted(p.name for p in system.of(Role.STORE))
        seconds = time.monotonic() - started

        if not expect:
            incomplete += 1
            rows.append(f"| {name} | missing answer key | | | | | |")
            continue
        tally = held_out if entry.get("held_out") else score
        required = {m["path"] for m in key.get("modules", [])}
        if required:
            tally.check(required <= components)
        expected_routes = cast("list[str] | None", expect.get("routes"))
        if expected_routes is None:
            incomplete += 1
            rows.append(f"| {name} | missing route identities | | | | | |")
            continue
        if expected_routes is not None:
            actual = {e.name for e in entry_points if e.kind is EntryKind.HTTP}
            if tally.check(actual == set(expected_routes)) != "yes":
                print(
                    f"{name}: missing {set(expected_routes) - actual}, "
                    f"unexpected {actual - set(expected_routes)}",
                    file=sys.stderr,
                )
                rows.append(f"| {name} | **route identities changed** | | | | | |")
        kind_ok = tally.check(decision.kind.value == expect["kind"])
        want_routes = cast("int", expect["http_routes"])
        routes_ok = tally.check(routes == want_routes)
        want_stores = sorted(cast("list[str]", expect["stores"]))
        stores_ok = tally.check(stores == want_stores)
        label = f"{name} (held out)" if entry.get("held_out") else name
        rows.append(
            f"| {label} | {decision.kind.value} ({kind_ok}) "
            f"| {_module_recall(key, components)} "
            f"| {routes} of {want_routes} ({routes_ok}) "
            f"| {_compare(stores, want_stores)} ({stores_ok}) "
            f"| {len(facts.facts)} | {seconds:.1f} s |"
        )
        print(rows[-1], file=sys.stderr)

    table = "\n".join(
        [
            "| Repo | Kind | Modules | HTTP routes | Stores | Facts | Time |",
            "|------|------|---------|-------------|--------|------:|-----:|",
            *rows,
        ]
    )
    summary = (
        f"Scored {len(repos) - incomplete}/{len(repos)} repos. Incomplete: {incomplete}. "
        f"Development repos: {score.passed} of {score.checks} checks passed. "
        f"Previously held-out repos: {held_out.passed} of {held_out.checks} checks passed."
    )
    (RESULTS / "summary.md").write_text(
        "# Evaluation results\n\nGenerated by `eval/run.py`. Times include cloning.\n\n"
        f"{summary}\n\n{table}\n",
        encoding="utf-8",
    )
    print(table)
    print(summary)
    failed = incomplete + (score.checks - score.passed) + (held_out.checks - held_out.passed)
    return 1 if failed else 0


def _answer_key(name: str) -> dict[str, object]:
    path = EVAL / "answers" / f"{name}.toml"
    if not path.exists():
        return {}
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _module_recall(key: dict[str, object], components: set[str]) -> str:
    modules = [str(m["path"]) for m in cast("list[dict[str, object]]", key.get("modules", []))]
    if not modules:
        return "none listed"
    found = [m for m in modules if m in components]
    missing = sorted(set(modules) - set(found))
    note = f" (missing {', '.join(missing)})" if missing else ""
    return f"{len(found)}/{len(modules)}{note}"


def _compare(found: list[str], wanted: list[str]) -> str:
    if found == wanted:
        return ", ".join(found) or "none"
    parts: list[str] = []
    extra = sorted(set(found) - set(wanted))
    missing = sorted(set(wanted) - set(found))
    if extra:
        parts.append(f"extra {', '.join(extra)}")
    if missing:
        parts.append(f"missing {', '.join(missing)}")
    return "; ".join(parts)


if __name__ == "__main__":
    raise SystemExit(main())
