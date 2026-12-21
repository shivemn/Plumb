"""Portable, evidence-only reports. No provider or inference required."""

from plumb.model import Claim, Fact, FactSet, Report, Section, Topic, Views
from plumb.views import today
from plumb.writer.plan import SECTIONS, SECTIONS_BY_KIND


def _priority(fact: Fact, topics: tuple[Topic, ...], key: str) -> int:
    if key == "contribute":
        text = fact.statement.lower()
        if "open issue #" in text or "contribution guide" in text:
            return 0
        if any(word in text for word in ("install", "uv sync", "setup")):
            return 1
        return 2 if "test" in text else 3
    return topics.index(fact.topic)


def _intro(facts: FactSet, views: Views) -> list[Claim]:
    """Lead with a real way into the project, backed by a matching observation."""
    claims: list[Claim] = []
    routes = [r for r in views.routes if r.kind == "HTTP route"]
    if routes:
        first = next((r for r in routes if "health" not in r.name.lower()), routes[0])
        route_fact = next(
            (
                f
                for f in facts.facts
                if f.statement.startswith(f"HTTP route {first.name} ")
                and first.place.path in f.statement
            ),
            None,
        )
        if route_fact:
            claims.append(
                Claim(
                    text=f"Start with {first.name} in {first.place.path} "
                    f"to see how {facts.repo.name} handles a request.",
                    fact_ids=[route_fact.id],
                )
            )
    elif views.api:
        first_name = views.api[0]
        api_fact = next(
            (
                f
                for f in facts.facts
                if f.topic == Topic.PUBLIC_API
                and first_name.name in f.statement
                and first_name.place.path in f.statement
            ),
            None,
        )
        if api_fact:
            claims.append(
                Claim(
                    text=f"Explore the public {first_name.kind} {first_name.name} "
                    f"in {first_name.place.path}.",
                    fact_ids=[api_fact.id],
                )
            )
    return claims


def baseline(facts: FactSet, views: Views | None) -> Report:
    sections: list[Section] = []
    used: set[str] = set()
    for key in SECTIONS_BY_KIND[facts.kind]:
        spec = SECTIONS[key]
        topics = spec.topics
        if key == "overview":
            topics = (
                Topic.KIND,
                Topic.PUBLIC_API,
                Topic.ENTRY_POINTS,
                Topic.LANGUAGES,
                Topic.BUILD,
            )
        if key == "contribute":
            topics = (Topic.CONTRIBUTE, Topic.ACTIVITY)
        candidates = [f for f in facts.facts if f.topic in topics and f.id not in used]

        chosen = sorted(
            candidates, key=lambda fact, order=topics, section=key: _priority(fact, order, section)
        )[: spec.max_claims]
        claims = _intro(facts, views) if key == "overview" and views else []
        if claims:
            chosen = [
                f
                for f in candidates
                if f.statement.endswith("found") and f.topic == Topic.ENTRY_POINTS
            ][:2]
        for fact in chosen:
            text = fact.statement.rstrip(".").replace("http routes", "HTTP routes")
            claims.append(Claim(text=text + ".", fact_ids=[fact.id]))
        if claims:
            sections.append(
                Section(
                    id=key,
                    title=spec.title,
                    claims=claims,
                )
            )
            used.update(i for claim in claims for i in claim.fact_ids)
    tour = [
        Claim(text=f.statement, fact_ids=[f.id]) for f in facts.facts if f.topic == Topic.GENERAL
    ]
    if tour:
        sections.append(Section(id="tour", title="File guide", claims=tour))
    for topic, title in (
        (Topic.WORKSPACE, "Workspace packages"),
        (Topic.CALLS, "Cross-file calls"),
        (Topic.RULES, "Decisions and calculations"),
    ):
        examples = [
            Claim(text=f.statement, fact_ids=[f.id]) for f in facts.facts if f.topic == topic
        ]
        if examples:
            sections.append(Section(id=topic.value, title=title, claims=examples))
    return Report(
        analyzer_revision=facts.analyzer_revision,
        repo=facts.repo,
        kind=facts.kind,
        mode="analysis",
        model="plumb:analysis",
        sections=sections,
        removed=[],
        facts=facts.facts,
        views=views,
        written_at=today(),
    )
