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
    """Use one request on success. Retry once with a simpler task on failure."""
    if client.name != FREE_ROUTER or client.model != "openrouter/free":
        raise ModelError("expected the free model router")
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

    # Let the free router select a currently available model on both attempts.
    # Dropping JSON mode on retry also admits models that support JSON by prompt only.
    for attempt in range(2):
        route = replace(client, timeout=25, retries=0, json_mode=attempt == 0)
        prompt = task.prompt
        if attempt:  # use the same references, with a shorter generation goal
            prompt += (
                "\nReturn just one useful sentence about a public function or a route. "
                "If neither appears, explain one project component. Use only one fact. "
                'Return JSON like {"claims":[{"text":"One sentence.","fact_ids":["f3"]}]}. '
                "Replace f3 with the exact fact ID from the data."
            )
        try:
            text = route.complete(task.system, prompt, max_tokens=1400)
            if not text.strip():
                log.warning("overview attempt %s: empty completion", attempt + 1)
                continue
            report = checked(text, client.name)
        except ModelError as error:
            # Log status only. Upstream error text can include credentials or repo data.
            log.warning(
                "overview attempt %s: provider status %s",
                attempt + 1,
                error.status or "unavailable",
            )
            if error.status in (401, 402, 403):
                break
            if error.status == 429:
                raise ModelError("rate limited") from None
        except (ValueError, TypeError, AttributeError, IndexError, KeyError):
            log.warning("overview attempt %s: unusable response", attempt + 1)
        else:
            if cache:
                cache.put(key, client.name, text)
            return report
    raise ModelError("no supported overview")
