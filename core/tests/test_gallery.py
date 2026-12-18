"""Protect the shipped examples against stale metadata and missing evidence."""

import json
import warnings
from datetime import date
from pathlib import Path
from typing import Any

from plumb.model import Report
from plumb.site import load_repos


def test_gallery_index_and_sources() -> None:
    web = Path(__file__).resolve().parents[2] / "web"
    folder = web / "reports"
    index: list[dict[str, Any]] = json.loads((folder / "index.json").read_text("utf-8"))["reports"]
    assert [item["slug"] for item in index] == [
        entry.slug for entry in load_repos(web / "repos.toml")
    ]
    for item in index:
        slug = item["slug"]
        report = Report.model_validate_json((folder / f"{slug}.json").read_bytes())
        assert report.repo.commit == item["commit"]
        assert report.written_at and report.written_at == item["written_at"]
        assert report.model == item["model"]
        age = (date.today() - date.fromisoformat(report.written_at)).days
        if age > 90:
            warnings.warn(f"{slug} is {age} days old. Review this example.", stacklevel=1)
        assert f"{report.repo.owner}/{report.repo.name}" == item["repo"]
        assert report.views
        assert report.views.routes_total in (None, len(report.views.routes))
        assert report.views.api_total in (None, len(report.views.api))
        ids = {fact.id for fact in report.facts}
        assert len(ids) == len(report.facts)
        claims = [claim for section in report.sections for claim in section.claims]
        assert len(claims) == item["kept"]
        assert all(claim.fact_ids and set(claim.fact_ids) <= ids for claim in claims)
        md = (folder / f"{slug}.md").read_text("utf-8")
        assert report.repo.commit in md
        assert all(f'id="{i}"' in md for i in ids)
