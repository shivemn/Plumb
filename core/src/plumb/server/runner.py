"""Run a single claimed job per subprocess, with a separate workspace and deadline."""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from plumb.server.jobs import open_store


def supervise(
    database: Path, workdir: Path, seconds: int, max_files: int, github: bool, once: bool
) -> None:
    workdir.mkdir(parents=True, exist_ok=True)
    store = open_store(database)
    retention = os.environ.get("PLUMB_RETENTION_DAYS", "")
    prune_at = 0.0
    try:
        while True:
            if time.monotonic() >= prune_at:
                store.prune(int(retention) if retention.isdecimal() else 0)
                prune_at = time.monotonic() + 3600
            job = store.claim(seconds)
            if job is None:
                if once:
                    return
                time.sleep(1)
                continue
            reason = "The worker stopped unexpectedly. Please retry."
            try:
                with TemporaryDirectory(
                    dir=workdir, prefix=job.id, ignore_cleanup_errors=True
                ) as tmp:
                    command = [
                        sys.executable,
                        "-m",
                        "plumb.server.runner",
                        str(database),
                        tmp,
                        job.id,
                        str(max_files),
                        str(int(github)),
                    ]
                    with subprocess.Popen(command, start_new_session=os.name != "nt") as child:
                        try:
                            child.wait(timeout=seconds if seconds > 0 else None)
                        except subprocess.TimeoutExpired:
                            reason = f"Analysis exceeded {seconds} seconds. Try a smaller repo."
                        finally:
                            if child.poll() is None:
                                if os.name == "nt":
                                    subprocess.run(
                                        ["taskkill", "/PID", str(child.pid), "/T", "/F"],
                                        check=False,
                                        capture_output=True,
                                    )
                                else:
                                    os.killpg(child.pid, signal.SIGKILL)
                                child.kill()
            finally:
                store.interrupt(job, reason)
            if once:
                return
    finally:
        store.close()


def execute() -> None:
    from plumb.cli import DEFAULT_CACHE, GITHUB_CACHE
    from plumb.github import GitHubClient
    from plumb.server.config import server_writer
    from plumb.server.worker import make_analyser, run_once
    from plumb.source import Limits

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    database, directory, job_id, files, github = sys.argv[1:]
    store = open_store(database)
    client = GitHubClient(os.getenv("GITHUB_TOKEN"), GITHUB_CACHE) if github == "1" else None
    try:
        job = store.get(job_id)
        if job is None:
            raise RuntimeError("Missing job")
        analyse = make_analyser(Path(directory), Limits(max_files=int(files)), client)
        run_once(store, analyse, server_writer(os.environ, DEFAULT_CACHE), claimed=job)
    finally:
        store.close()
        if client:
            client.close()


if __name__ == "__main__":
    execute()
