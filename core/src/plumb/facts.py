"""Turn what the analysis found into facts, each with its evidence."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from pathlib import PurePosixPath

from plumb.activity import Activity, describe_hours
from plumb.contrib import Step
from plumb.entrypoints import EntryKind, EntryPoint
from plumb.flow import Flow, layers
from plumb.flow import Step as FlowStep
from plumb.graph import component_edges, most_used, mutual_components
from plumb.history import History
from plumb.imports import Edge
from plumb.inventory import Category, FileInfo
from plumb.kind import KindDecision
from plumb.landmarks import landmarks
from plumb.model import (
    CommitEvidence,
    Evidence,
    Fact,
    FactSet,
    FileEvidence,
    IssueEvidence,
    RepoKind,
    RepoRef,
    Topic,
)
from plumb.publicapi import NameKind, PublicApi, PublicName
from plumb.source import Checkout
from plumb.system import Clue, Migrations, Role, System

# Files that say how a repo is built, run or deployed. Later stages read
# these to find services, databases and entry points.
_BUILD_FILES = (
    "Dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml",
    "pyproject.toml", "setup.py", "requirements.txt", "package.json", "pom.xml",
    "build.gradle", "build.gradle.kts", "go.mod", "Cargo.toml", "Makefile", "Procfile",
    "render.yaml", "fly.toml", "vercel.json", "netlify.toml", "composer.json", "Gemfile",
    "Package.swift", "pubspec.yaml", "CMakeLists.txt", "mix.exs", "build.zig", "build.sbt",
)  # fmt: skip


# Increment when detection semantics change. Old saved analyses have no revision.
ANALYZER_REVISION = 10


class FactBuilder:
    def __init__(self) -> None:
        self.facts: list[Fact] = []
        self.topic = Topic.GENERAL  # set by each add_*_facts function

    def add(self, statement: str, evidence: Sequence[Evidence]) -> str:
        fact_id = f"f{len(self.facts) + 1}"
        fact = Fact(id=fact_id, topic=self.topic, statement=statement, evidence=list(evidence))
        self.facts.append(fact)
        return fact_id


def build_facts(
    checkout: Checkout,
    files: list[FileInfo],
    history: History | None,
    edges: list[Edge] | None = None,
    entry_points: list[EntryPoint] | None = None,
    system: System | None = None,
    settings: dict[str, list[Clue]] | None = None,
    decision: KindDecision | None = None,
    migrations: list[Migrations] | None = None,
    steps: list[Step] | None = None,
    activity: Activity | None = None,
    api: PublicApi | None = None,
    flows: list[Flow] | None = None,
    extra: dict[Topic, list[tuple[str, list[FileEvidence]]]] | None = None,
) -> FactSet:
    builder = FactBuilder()
    kind = decision.kind if decision else RepoKind.UNKNOWN
    builder.topic = Topic.KIND
    if decision is not None and decision.clues:
        builder.add(
            f"Looks like a {decision.kind.value} repo: {decision.reason}",
            [FileEvidence(path=c.path, start_line=c.line, end_line=c.line) for c in decision.clues],
        )
    add_language_facts(builder, files)
    add_skipped_facts(builder, files)
    add_build_file_facts(builder, files)
    if system is not None:
        add_system_facts(builder, system)
    if settings:
        add_setting_facts(builder, settings)
    builder.topic = Topic.MIGRATIONS
    for item in migrations or []:
        first, last = item.files[0], item.files[-1]
        builder.add(
            f"{_plural(len(item.files), f'{item.tool} database migration')} in {item.folder}",
            [FileEvidence(path=first)] + ([FileEvidence(path=last)] if last != first else []),
        )
    if entry_points:
        add_entry_point_facts(builder, entry_points)
    if api is not None and api.names:
        add_api_facts(builder, api)
    if flows:
        add_flow_facts(builder, flows)
    if steps:
        add_step_facts(builder, steps)
    if activity is not None:
        add_activity_facts(builder, activity)
    if edges:
        add_graph_facts(builder, edges)
    if history is not None:
        add_history_facts(builder, history)
    # Append landmarks after extractor facts to keep existing citation IDs stable.
    builder.topic = Topic.GENERAL
    for statement, evidence in landmarks(checkout.path, files, checkout.name):
        builder.add(statement, evidence)
    for topic, records in (extra or {}).items():
        builder.topic = topic
        for statement, refs in records:
            builder.add(statement, refs)
    return FactSet(
        analyzer_revision=ANALYZER_REVISION,
        repo=RepoRef(
            owner="local" if checkout.dirty else checkout.owner,
            name=checkout.name,
            commit=checkout.commit,
        ),
        kind=kind,
        facts=builder.facts,
    )


def add_language_facts(builder: FactBuilder, files: list[FileInfo]) -> None:
    builder.topic = Topic.LANGUAGES
    by_language: defaultdict[str, list[FileInfo]] = defaultdict(list)
    for info in files:
        if info.language and info.category is Category.SOURCE:
            by_language[info.language].append(info)
    ranked = sorted(by_language.items(), key=lambda item: -sum(f.lines for f in item[1]))
    for language, infos in ranked:
        lines = sum(f.lines for f in infos)
        largest = sorted(infos, key=lambda f: (-f.lines, f.path))[:3]
        builder.add(
            f"{_plural(len(infos), 'source file')} in {language}, {lines:,} lines in all",
            [FileEvidence(path=f.path) for f in largest],
        )


def add_skipped_facts(builder: FactBuilder, files: list[FileInfo]) -> None:
    builder.topic = Topic.SKIPPED
    for category in (Category.VENDORED, Category.GENERATED, Category.EXAMPLE):
        skipped = [f for f in files if f.category is category]
        if not skipped:
            continue
        folders = Counter(_top_folder(f.path) for f in skipped)
        examples = [
            next(f for f in skipped if _top_folder(f.path) == top)
            for top, _ in folders.most_common(3)
        ]
        builder.add(
            f"{_plural(len(skipped), f'{category.value} file')} left out of the analysis",
            [FileEvidence(path=f.path) for f in examples],
        )


def add_build_file_facts(builder: FactBuilder, files: list[FileInfo]) -> None:
    builder.topic = Topic.BUILD
    for info in files:
        if info.category in (
            Category.VENDORED,
            Category.GENERATED,
            Category.EXAMPLE,
            Category.BINARY,
        ):
            continue
        pure = PurePosixPath(info.path)
        if pure.name in _BUILD_FILES:
            builder.add(f"Build or deploy file {info.path}", [FileEvidence(path=info.path)])
        elif pure.parts[:2] == (".github", "workflows") and pure.suffix in (".yml", ".yaml"):
            builder.add(f"GitHub Actions workflow {info.path}", [FileEvidence(path=info.path)])


_ROLE_LABELS = {
    Role.SERVICE: "Service run from this repo",
    Role.STORE: "Database, cache or queue",
    Role.MONITORING: "Monitoring",
    Role.OUTSIDE: "Outside service",
    Role.CONTAINER: "Other container",
}


def add_system_facts(builder: FactBuilder, system: System) -> None:
    builder.topic = Topic.SYSTEM
    for role, label in _ROLE_LABELS.items():
        for part in system.of(role):
            details = "; ".join(dict.fromkeys(c.detail for c in part.clues))
            builder.add(
                f"{label}: {part.name} ({details})",
                [
                    FileEvidence(path=c.path, start_line=c.line, end_line=c.line)
                    for c in part.clues[:5]
                ],
            )


def add_setting_facts(
    builder: FactBuilder, settings: dict[str, list[Clue]], limit: int = 30
) -> None:
    builder.topic = Topic.SETTINGS
    for name, clues in list(settings.items())[:limit]:
        places = ", ".join(c.path for c in clues)
        builder.add(
            f"Setting {name} is read from the environment in {places}",
            [FileEvidence(path=c.path, start_line=c.line, end_line=c.line) for c in clues],
        )


_ENTRY_LABELS = {
    EntryKind.HTTP: "HTTP route",
    EntryKind.COMMAND: "Command",
    EntryKind.CONSUMER: "Queue consumer",
    EntryKind.SCHEDULED: "Scheduled job",
    EntryKind.TASK: "Background task",
    EntryKind.MAIN: "Program entry",
    EntryKind.SCRIPT: "Package script",
}


def add_entry_point_facts(builder: FactBuilder, entry_points: list[EntryPoint]) -> None:
    """One fact per kind with a count, then one per entry point, up to a limit per kind."""
    builder.topic = Topic.ENTRY_POINTS
    for kind, label in _ENTRY_LABELS.items():
        found = [e for e in entry_points if e.kind is kind]
        if not found:
            continue
        builder.add(
            f"{_plural(len(found), label.lower())} found",
            [FileEvidence(path=e.path, start_line=e.line, end_line=e.line) for e in found[:3]],
        )
        for entry in found[:40]:
            via = f" ({entry.framework})" if entry.framework else ""
            settings = [
                FileEvidence(path=path, start_line=line, end_line=line)
                for path, line in entry.resolved_from
            ]
            builder.add(
                f"{label} {entry.name}{via} in {entry.path}",
                [FileEvidence(path=entry.path, start_line=entry.line, end_line=entry.line)]
                + settings,
            )


_API_ORDER = (
    NameKind.FUNCTION,
    NameKind.CLASS,
    NameKind.INTERFACE,
    NameKind.MODULE,
    NameKind.VALUE,
)
_API_LABELS = {
    NameKind.FUNCTION: "function",
    NameKind.CLASS: "class",
    NameKind.INTERFACE: "interface",
    NameKind.MODULE: "module",
    NameKind.VALUE: "name",
    NameKind.EXCEPTION: "exception",
}


def _api_evidence(name: PublicName) -> list[Evidence]:
    found: list[Evidence] = [FileEvidence(path=name.path, start_line=name.line, end_line=name.line)]
    if name.exported_from and name.exported_from != name.path:
        found.append(FileEvidence(path=name.exported_from))
    return found


def add_api_facts(builder: FactBuilder, api: PublicApi, limit: int = 30) -> None:
    """A count by kind, one fact per public name up to a limit, and the exceptions together."""
    builder.topic = Topic.PUBLIC_API
    counts = Counter(n.kind for n in api.names)
    parts = [
        _plural(counts[kind], _API_LABELS[kind])
        for kind in (*_API_ORDER, NameKind.EXCEPTION)
        if counts[kind]
    ]
    summary = (
        f"The Go package {api.package} exports {len(api.names)} top-level functions"
        if api.root == "go.mod"
        else f"{api.root} makes {_plural(len(api.names), 'name')} public for code that uses "
        f"{api.package}: {', '.join(parts)}"
    )
    builder.add(
        summary,
        [FileEvidence(path=api.root)]
        if api.root != "go.mod"
        else [FileEvidence(path=path) for path in sorted({n.path for n in api.names})[:5]],
    )
    ranked = sorted(
        (n for n in api.names if n.kind is not NameKind.EXCEPTION),
        key=lambda n: (_API_ORDER.index(n.kind), not n.summary),
    )
    for name in ranked[:limit]:
        call = f"({name.signature})" if name.kind is NameKind.FUNCTION else ""
        if name.forms > 1:
            call += f" (one of {name.forms} forms)"
        about = f": {name.summary}" if name.summary else ""
        builder.add(
            f"Public {_API_LABELS[name.kind]} {name.name}{call} in {name.path}{about}",
            _api_evidence(name),
        )
    exceptions = [n for n in api.names if n.kind is NameKind.EXCEPTION]
    if exceptions:
        shown = ", ".join(n.name for n in exceptions[:15])
        more = f" and {len(exceptions) - 15:,} more" if len(exceptions) > 15 else ""
        builder.add(
            f"Public exceptions: {shown}{more}",
            [e for n in exceptions[:5] for e in _api_evidence(n)[:1]],
        )


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _flow_statement(flow: Flow, limit: int = 6) -> str:
    """Who calls whom, without claiming an order the code may not follow.

    A file is named the first time a step from it appears; a name shared by two
    steps keeps its file every time, so "create_user" is never ambiguous.
    """
    shown = flow.steps[:limit]
    counts = Counter(s.name for s in shown)
    named_files: set[str] = set()

    def label(step: FlowStep) -> str:
        if counts[step.name] > 1 or step.path not in named_files:
            named_files.add(step.path)
            return f"{step.name} in {step.path}"
        return step.name

    def short(step: FlowStep) -> str:  # a step already introduced
        return f"{step.name} in {step.path}" if counts[step.name] > 1 else step.name

    first = shown[0]
    parts = [f"{flow.route.name} is handled by {label(first)}"]
    before = [s for s in shown if s.before]
    if before:
        parts.append(f"the framework first runs {_and([label(s) for s in before])}")
    for index, caller in enumerate(shown):
        called = [s for s in shown if s.caller == index and not s.before]
        if called:
            parts.append(f"{short(caller)} calls {_and([label(s) for s in called])}")
    if len(flow.steps) > limit:
        parts.append(f"{_plural(len(flow.steps) - limit, 'more step')} not shown")
    for touch in flow.touches:
        who = short(flow.steps[touch.by]) if touch.by < len(shown) else short(first)
        parts.append(f"{who} reaches {touch.what} ({touch.call} in {touch.path})")
    return "; ".join(parts)


def add_flow_facts(builder: FactBuilder, flows: list[Flow], limit: int = 10) -> None:
    """The usual path through the code, then example routes with different paths."""
    builder.topic = Topic.FLOW
    chains = Counter(layers(f) for f in flows if len(layers(f)) > 1)
    chain, count = chains.most_common(1)[0] if chains else ((), 0)
    if count >= 2:
        examples = [f for f in flows if layers(f) == chain][:3]
        builder.add(
            f"{count:,} of {_plural(len(flows), 'traced route')} pass through "
            f"{' then '.join(chain)}",
            [
                FileEvidence(
                    path=f.steps[0].path, start_line=f.steps[0].line, end_line=f.steps[0].line
                )
                for f in examples
            ],
        )
    touched = Counter(what for f in flows for what in {t.what for t in f.touches})
    for what, count in touched.most_common():
        first = next(t for f in flows for t in f.touches if t.what == what)
        builder.add(
            f"{count:,} of {_plural(len(flows), 'traced route')} reach {what}",
            [FileEvidence(path=first.path, start_line=first.line, end_line=first.line)],
        )
    # Example routes: the ones that go furthest, one or two per distinct path.
    shown: Counter[tuple[str, ...]] = Counter()
    ranked = sorted(flows, key=lambda f: (-len(set(layers(f))), -len(f.touches), -len(f.steps)))
    for flow in ranked:
        if len(shown) >= limit or shown[layers(flow)] >= 2:
            continue
        if len(flow.steps) < 2 and not flow.touches:
            continue
        shown[layers(flow)] += 1
        route = flow.route
        evidence: list[Evidence] = [
            FileEvidence(path=route.path, start_line=route.line, end_line=route.line)
        ]
        evidence += [
            FileEvidence(path=s.path, start_line=s.line, end_line=s.line) for s in flow.steps[:6]
        ]
        evidence += [
            FileEvidence(path=t.path, start_line=t.line, end_line=t.line) for t in flow.touches
        ]
        builder.add(_flow_statement(flow), evidence)


def add_step_facts(builder: FactBuilder, steps: list[Step], limit: int = 24) -> None:
    builder.topic = Topic.CONTRIBUTE
    seen: set[str] = set()
    # Steps that test another repository come last: they say least about this one.
    steps = sorted(steps, key=lambda step: bool(step.other_repo))
    for step in steps:
        if len(seen) >= limit or (step.command and step.command in seen):
            continue
        seen.add(step.command or f"{step.path}:{step.name}")
        where = [FileEvidence(path=step.path, start_line=step.line, end_line=step.line)]
        if step.kind == "make":
            builder.add(f"Makefile target {step.name} runs: {step.command}", where)
        elif step.kind == "ci":
            named = f'CI step "{step.name}"' if step.name else "A CI step"
            job = f" in job {step.job}" if step.job else ""
            directory = f" from {step.directory}" if step.directory else ""
            text = f"{named}{job} of {step.path}{directory} runs: {step.command}"
            if step.other_repo:
                text += (
                    f" (this job checks out {step.other_repo}, so it tests that repository "
                    "against this one rather than this repository's own code)"
                )
            builder.add(text, where)
        else:
            builder.add(f'Contribution guide {step.path} has a section "{step.name}"', where)


def add_activity_facts(builder: FactBuilder, activity: Activity, limit: int = 8) -> None:
    builder.topic = Topic.ACTIVITY
    starters = activity.starters
    if starters:
        builder.add(
            f"{_plural(len(starters), 'open issue')} labelled for newcomers, "
            f"out of {activity.open_issues:,} open issues read",
            [IssueEvidence(number=s.issue.number) for s in starters[:3]],
        )
    for starter in starters[:limit]:
        issue = starter.issue
        labels = ", ".join(issue.labels)
        names = f"; it names {', '.join(starter.files)}" if starter.files else ""
        builder.add(
            f'Open issue #{issue.number} "{issue.title}" is labelled {labels}{names}',
            [IssueEvidence(number=issue.number), *(FileEvidence(path=f) for f in starter.files)],
        )
    speed = activity.speed
    if speed is None:
        return
    builder.add(
        f"Recently closed pull requests were merged a median of "
        f"{describe_hours(speed.hours_to_merge)} after being opened "
        f"({_plural(len(speed.merged), 'merged pull request')} measured)",
        [IssueEvidence(number=n) for n in speed.merged[:3]],
    )
    if speed.hours_to_review is not None:
        builder.add(
            f"Their first review by someone other than the author came a median of "
            f"{describe_hours(speed.hours_to_review)} after opening "
            f"({_plural(len(speed.reviewed), 'pull request')} measured)",
            [IssueEvidence(number=n) for n in speed.reviewed[:3]],
        )


def add_graph_facts(builder: FactBuilder, edges: list[Edge], limit: int = 15) -> None:
    builder.topic = Topic.STRUCTURE
    # Tests using the code they test says little about how the code is laid
    # out, so links from test folders come after the rest and only two show.
    components = component_edges(edges)
    tests = [c for c in components if _is_test_folder(c.source)]
    components = [c for c in components if c not in tests] + tests[:2]
    for item in components[:limit]:
        builder.add(
            f"Code in {item.source} uses code in {item.target} "
            f"({_plural(item.count, 'reference')})",
            [_line(e) for e in item.examples],
        )
    for forward, back in mutual_components(components):
        builder.add(
            f"{forward.source} and {forward.target} each use the other",
            [_line(forward.examples[0]), _line(back.examples[0])],
        )
    for target, users in most_used(edges):
        sources = len({e.source for e in users})
        if sources < 3:
            break
        builder.add(
            f"{target} is used by {_plural(sources, 'other file')}",
            [FileEvidence(path=target), *(_line(e) for e in users[:2])],
        )


def _is_test_folder(folder: str) -> bool:
    return any(
        part in ("test", "tests", "testing", "spec", "__tests__") for part in folder.split("/")
    )


def _line(edge: Edge) -> FileEvidence:
    return FileEvidence(path=edge.source, start_line=edge.line, end_line=edge.line)


# A file has to change at least this often to count as a hot spot.
MIN_HOT_COMMITS = 3


def add_history_facts(builder: FactBuilder, history: History, limit: int = 10) -> None:
    builder.topic = Topic.HISTORY
    window = f"between {history.since:%d %b %Y} and {history.until:%d %b %Y}"
    if history.commits:
        builder.add(
            f"{_plural(len(history.commits), 'commit')} {window}",
            [CommitEvidence(sha=c.sha) for c in history.commits[:3]],
        )
    for item in history.hot_files(limit):
        if item.commits < MIN_HOT_COMMITS:
            break
        builder.add(
            f"{item.path} changed in {_plural(item.commits, 'commit')} "
            f"by {_plural(item.authors, 'author')} {window}",
            [FileEvidence(path=item.path), *(CommitEvidence(sha=s) for s in item.recent_shas[:3])],
        )
    for coupling in history.couplings[:limit]:
        builder.add(
            f"{coupling.a} and {coupling.b} changed in the same commit "
            f"{_plural(coupling.together, 'time')} {window}",
            [FileEvidence(path=coupling.a), FileEvidence(path=coupling.b)],
        )


def _top_folder(path: str) -> str:
    parts = PurePosixPath(path).parts
    for i, part in enumerate(parts):
        if part in ("node_modules", "vendor", "dist", "build", "target", "third_party"):
            return "/".join(parts[: i + 1])
    return parts[0] if len(parts) > 1 else "."


def _plural(count: int, noun: str) -> str:
    if count == 1:
        return f"1 {noun}"
    if noun.endswith("entry"):
        return f"{count:,} {noun[:-1]}ies"
    return f"{count:,} {noun}" + ("es" if noun.endswith(("s", "x", "ch", "sh")) else "s")
