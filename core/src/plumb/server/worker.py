"""Run queued jobs, one at a time: analyse the repo, then write its report.

The report is written by the server's own model only while it is under its
daily cap. The browser can always summarize the analysis locally, including
when the quota is exhausted or the provider returns no supported claims.
Each job has a time limit, and its clone is deleted when it finishes, so
the server's disk does not fill up.
"""

from __future__ import annotations

import logging
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from plumb.baseline import baseline
from plumb.github import GitHubClient
from plumb.gitutil import GitError
from plumb.model import Report
from plumb.pipeline import Analysis, analyse_repo
from plumb.server.jobs import Job, JobStore
from plumb.server.overview import FREE_ROUTER, write_overview
from plumb.site import write_full_report
from plumb.source import Limits, SourceError
from plumb.views import build_views
from plumb.writer.models import ChatClient, ModelClient, ModelError, ResponseCache

log = logging.getLogger("plumb.worker")

Analyse = Callable[[Job, Callable[[str], None]], Analysis]


class JobTimeout(Exception):
    pass


@dataclass
class ServerWriter:
    """The server's own model, with a cap on reports per day."""

    client: ModelClient
    cache: ResponseCache | None
    daily_reports: int

    def has_room(self, store: JobStore) -> bool:
        since = datetime.now(UTC) - timedelta(days=1)
        return store.reports_written_since(since) < self.daily_reports

    def write(self, analysis: Analysis) -> Report:
        if isinstance(self.client, ChatClient) and self.client.name == FREE_ROUTER:
            summary = write_overview(analysis.facts, self.client, self.cache)
            direct = baseline(analysis.facts, build_views(analysis))
            return summary.model_copy(
                update={
                    "sections": summary.sections
                    + [s for s in direct.sections if s.id != "overview"],
                    "views": direct.views,
                    "facts": direct.facts,
                    "written_at": direct.written_at,
                }
            )
        return write_full_report(analysis, self.client, self.cache)


def make_analyser(
    workdir: Path, limits: Limits | None = None, github: GitHubClient | None = None
) -> Analyse:
    def analyse(job: Job, progress: Callable[[str], None]) -> Analysis:
        # Always a URL: "owner/name" could also name a folder on the server.
        url = f"https://github.com/{job.repo}"
        return analyse_repo(
            url, workdir, commit=job.commit, limits=limits, github=github, progress=progress
        )

    return analyse


class time_limit:  # noqa: N801
    """Cooperative deadline for embedded callers. CLI jobs have a hard process deadline."""

    def __init__(self, seconds: int) -> None:
        self.seconds = seconds

    def __enter__(self) -> None:
        self.deadline = time.monotonic() + self.seconds

    def __exit__(self, *exc: object) -> None:
        if self.seconds > 0 and exc[0] is None and time.monotonic() >= self.deadline:
            raise JobTimeout(f"the analysis took longer than {self.seconds} seconds")


def run_once(
    store: JobStore,
    analyse: Analyse,
    writer: ServerWriter | None = None,
    seconds: int = 0,
    workdir: Path | None = None,
    claimed: Job | None = None,
) -> Job | None:
    """Claim and run one job. Returns the job, or None if the queue was empty."""
    job = claimed or store.claim()
    if job is None:
        return None
    started = time.monotonic()

    previous = "Preparing job"
    checkpoint = started

    def progress(stage: str) -> None:
        nonlocal previous, checkpoint
        now = time.monotonic()
        log.info("job %s: %s took %.2f s", job.id, previous, now - checkpoint)
        previous, checkpoint = stage, now
        store.set_stage(job.id, stage)

    analysis: Analysis | None = None
    try:
        with time_limit(seconds):
            analysis = analyse(job, progress)
            facts = analysis.facts.model_dump_json()
            commit = analysis.checkout.commit
            views = build_views(analysis).model_dump_json()
            report = None
            note = None
            if writer is not None and writer.has_room(store):
                store.checkpoint(job, commit, facts, views)
                try:
                    report = writer.write(analysis)
                except ModelError as error:
                    reason = "rate limited" if "rate limited" in str(error) else "unavailable"
                    note = f"The model is {reason}. The code analysis is ready."
                    log.warning("job %s: model %s", job.id, reason)
        store.finish(
            job.id,
            commit,
            facts,
            report.model_dump_json() if report else None,
            views,
            note,
            attempt=job.started_at,
        )
        log.info("job %s done in %.1f s", job.id, time.monotonic() - started)
    except SourceError as error:
        store.interrupt(job, str(error))
    except GitError:
        store.interrupt(job, "Git could not read this repo. Check the URL and public access.")
    except JobTimeout as error:
        store.interrupt(job, f"{error}; try a smaller repo")
    except Exception as error:
        store.interrupt(job, "the analysis stopped with an internal error")
        log.error("job %s stopped: %s", job.id, type(error).__name__)
    finally:
        # The facts and report are kept; the clone is not needed again.
        if workdir is not None:
            shutil.rmtree(workdir / job.repo.replace("/", "__"), ignore_errors=True)
    return store.get(job.id)


def run_forever(
    store: JobStore,
    analyse: Analyse,
    writer: ServerWriter | None = None,
    seconds: int = 0,
    workdir: Path | None = None,
    poll_seconds: float = 1.0,
    stop: threading.Event | None = None,
) -> None:
    while stop is None or not stop.is_set():
        if run_once(store, analyse, writer, seconds, workdir) is None:
            time.sleep(poll_seconds)
