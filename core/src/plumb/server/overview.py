"""A bounded, verified overview for the public free-model worker."""

from __future__ import annotations

import logging
from dataclasses import replace

from plumb.model import FactSet, Report
from plumb.verify import verify
from plumb.writer.models import ChatClient, ModelError, ResponseCache
from plumb.writer.plan import plan_overview
from plumb.writer.write import Draft, parse_answer

log = logging.getLogger("plumb.worker")
FREE_ROUTER = "openrouter:openrouter/free"
LEGACY_MODEL = "openrouter:nvidia/nemotron-3-ultra-550b-a55b:free"


def write_overview(facts: FactSet, client: ChatClient, cache: ResponseCache | None) -> Report:
    """Use one request on success. Retry once with a different free route on failure."""
    task = plan_overview(facts)
    if not task.facts:
        raise ModelError("no overview facts")

    def checked(text: str, name: str) -> Report:
        claims = [c for c in parse_answer(text).claims if 10 <= len(c.text.strip()) <= 500]
        report = verify([Draft(task, claims)], facts, name)
        if not report.sections[0].claims:
            raise ValueError("no supported sentences")
        return report

    key = ResponseCache.key(client.name, task.system, task.cache_text)
    cached = cache.get(key) if cache else None
    if cached:
        try:
            return checked(cached, client.name)
        except ValueError:
            pass

    # The router selects only free models. Never fall back to an unpriced model.
    for spec in (FREE_ROUTER, LEGACY_MODEL):
        route = replace(
            client,
            name=spec,
            model=spec.partition(":")[2],
            timeout=25,
            retries=0,
            json_mode=spec == FREE_ROUTER,
        )
        try:
            text = route.complete(task.system, task.prompt, max_tokens=1200)
            report = checked(text, spec)
        except ModelError as error:
            # Log status only. Upstream error text can include credentials or repo data.
            log.warning("overview %s: provider status %s", spec, error.status or "unavailable")
            if error.status in (401, 402, 403):
                break
            if error.status == 429:
                raise ModelError("rate limited") from None
        except (ValueError, TypeError, AttributeError, IndexError, KeyError):
            log.warning("overview %s: unusable response", spec)
        else:
            if cache and spec == client.name:
                cache.put(key, spec, text)
            return report
    raise ModelError("no supported overview")
