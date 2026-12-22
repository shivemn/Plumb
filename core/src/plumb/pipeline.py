"""Run every analysis step on a repo, in order, without AI."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from plumb.activity import Activity, read_activity
from plumb.contrib import find_steps
from plumb.deps import Dependency, find_dependencies
from plumb.entrypoints import EntryPoint, find_entry_points
from plumb.facts import build_facts
from plumb.flow import Flow, trace_flows
from plumb.github import GitHubClient
from plumb.golang import analyze_go
from plumb.graph import all_edges
from plumb.history import History, is_shallow, mine
from plumb.imports import Edge
from plumb.insights import examples
from plumb.inventory import Category, FileInfo, build_inventory
from plumb.jsimports import project_resolver
from plumb.kind import KindDecision, decide_kind
from plumb.libapi import find_public_api, js_api
from plumb.model import FactSet, PackageInventory, RepoKind, Topic
from plumb.packages import package_inventory
from plumb.publicapi import PublicApi
from plumb.source import Checkout, Limits, fetch
from plumb.system import Clue, Migrations, System, find_migrations, find_settings, find_system
from plumb.usage import UsageIndex
from plumb.workspaces import discover


@dataclass(frozen=True)
class Analysis:
    checkout: Checkout
    files: list[FileInfo]
    history: History | None  # None for a shallow clone, where counts would be wrong
    edges: list[Edge]
    entry_points: list[EntryPoint]
    deps: list[Dependency]
    system: System
    decision: KindDecision
    migrations: list[Migrations]
    facts: FactSet
    activity: Activity | None = None  # None when GitHub was not asked
    api: PublicApi | None = None  # only looked for in a library
    flows: list[Flow] = field(default_factory=list[Flow])

    oversized: int = 0
    packages: PackageInventory | None = None

    @property
    def first_party(self) -> set[str]:
        return {f.path for f in self.files if f.category in (Category.SOURCE, Category.TEST)}


def _quiet(stage: str) -> None:
    pass


def analyse_repo(
    ref: str,
    workdir: Path,
    *,
    commit: str | None = None,
    window_days: int = 90,
    limits: Limits | None = None,
    github: GitHubClient | None = None,
    progress: Callable[[str], None] | None = None,
) -> Analysis:
    """Fetch `ref` and run every analysis step. Raises SourceError if it cannot be fetched.

    With a GitHub client, starter issues and review speed are read too; a
    local folder that is not a GitHub clone has neither.
    """
    say = progress or _quiet
    say("Fetching the repo")
    checkout = fetch(ref, workdir=workdir, limits=limits, commit=commit)
    say("Reading files and history")
    inventory = build_inventory(checkout.path)
    max_file_bytes = (limits or Limits()).max_file_bytes
    files = [f for f in inventory if f.size <= max_file_bytes]
    oversized = len(inventory) - len(files)
    first_party = {f.path for f in files if f.category in (Category.SOURCE, Category.TEST)}
    history = (
        None
        if is_shallow(checkout.path)
        else mine(checkout.path, window_days=window_days, keep=first_party)
    )
    say("Finding services, routes and imports")
    workspace = discover(checkout.path, files)
    resolver = project_resolver(checkout.path, files, workspace)
    edges = all_edges(checkout.path, files, resolver)
    entry_points = find_entry_points(checkout.path, files)
    go_targets: dict[tuple[str, int, str], str] = {}
    go_edges, go_mains = analyze_go(checkout.path, files, go_targets)
    edges.extend(go_edges)
    workspace.record_imports((e.source, e.target, e.line) for e in edges)
    entry_points.extend(go_mains)
    deps = find_dependencies(checkout.path, files)
    system = find_system(checkout.path, files, checkout.name, deps)
    settings = find_settings(checkout.path, files)
    decision = decide_kind(files, entry_points, system, deps, checkout.path, workspace)
    migrations = find_migrations(files)
    steps = find_steps(checkout.path, files)
    say("Tracing requests through the code")
    flows = trace_flows(checkout.path, files, entry_points, resolver)
    say("Following calls and checking decisions")
    packages = package_inventory(checkout.path, inventory)
    usage = UsageIndex(packages, deps, files, edges)
    calls, rules = examples(checkout.path, files, resolver, flows, edges, go_targets, usage)
    api = None
    if decision.kind is RepoKind.LIBRARY:
        api = find_public_api(checkout.path, files, edges, checkout.name)
    elif decision.kind is RepoKind.SMALL and any(f.path == "package.json" for f in files):
        package = js_api(checkout.path, files)
        if package and package.names:
            api = package
            decision = KindDecision(
                RepoKind.LIBRARY,
                "a package with a public JavaScript API",
                (Clue(package.root, 1, "package entry point"),),
            )
    activity = None
    if github is not None and checkout.owner != "local":
        say("Reading issues and pull requests")
        paths = {f.path for f in files}
        activity = read_activity(github, checkout.owner, checkout.name, paths)
    facts = build_facts(
        checkout,
        files,
        history,
        edges,
        entry_points,
        system,
        settings,
        decision,
        migrations,
        steps,
        activity,
        api,
        flows,
        extra={Topic.WORKSPACE: workspace.records, Topic.CALLS: calls, Topic.RULES: rules},
    )
    return Analysis(
        checkout,
        files,
        history,
        edges,
        entry_points,
        deps,
        system,
        decision,
        migrations,
        facts,
        activity,
        api,
        flows,
        oversized=oversized,
        packages=usage.result(),
    )
