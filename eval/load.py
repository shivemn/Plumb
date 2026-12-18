"""Exercise only a local Plumb stack. Use a fresh volume with no model keys."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

API = "http://127.0.0.1:8000/api"
STATE = Path(__file__).resolve().parents[1] / ".plumb" / "load-state.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-restart", action="store_true")
    args = parser.parse_args()
    with httpx.Client(base_url=API, timeout=35, trust_env=False) as client:
        health = client.get("/health").raise_for_status().json()
        assert health["ready"] and not health["server_model"]
        print("Storage", health["storage"])
        if args.verify_restart:
            state = json.loads(STATE.read_text("utf-8"))
            for url, digest in state.items():
                assert (
                    hashlib.sha256(client.get(url).raise_for_status().content).hexdigest() == digest
                )
            print(f"Verified {len(state)} unchanged responses after restart")
            return
        projects = json.loads(Path(__file__).with_name("launch-answers.json").read_text("utf-8"))

        def submit(repo: str) -> str:
            response = client.post("/jobs", json={"repo": repo, "commit": projects[repo]["commit"]})
            return response.raise_for_status().json()["id"]

        start = time.monotonic()
        with ThreadPoolExecutor(max_workers=16) as pool:
            submitted = list(pool.map(submit, list(projects) * 8))
        ids = set(submitted)
        assert len(ids) == len(projects) and all(
            len(set(submitted[i :: len(projects)])) == 1 for i in range(len(projects))
        )
        print(
            f"48 submissions, {len(ids)} unique jobs in {time.monotonic() - start:.2f}s", flush=True
        )
        pending = ids.copy()
        while pending:
            assert time.monotonic() - start < 600
            for job in pending.copy():
                data = client.get("/jobs/" + job).raise_for_status().json()
                assert data["status"] != "failed", data["error"]
                if data["status"] == "done":
                    assert data["commit"] == projects[data["repo"]]["commit"]
                    print(data["repo"], round(time.monotonic() - start, 2), flush=True)
                    pending.remove(job)
            if pending:
                time.sleep(0.5)
        state = {}
        paths = []
        for job in sorted(ids):
            for suffix in ("/analysis", "/facts", "/views"):
                path = "/jobs/" + job + suffix
                state[path] = hashlib.sha256(
                    client.get(path).raise_for_status().content
                ).hexdigest()
                paths.append(path)
            paths.extend(("/jobs/" + job, "/health"))
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps(state), encoding="utf-8")

        def fetch(i: int) -> float:
            path = paths[i % len(paths)]
            before = time.perf_counter()
            response = client.get(path)
            elapsed = (time.perf_counter() - before) * 1000
            response.raise_for_status()
            if path in state:
                assert hashlib.sha256(response.content).hexdigest() == state[path]
            elif path == "/health":
                assert response.json()["ready"]
            else:
                assert response.json()["status"] == "done"
            return elapsed

        for concurrency in (1, 8, 32):
            start = time.perf_counter()
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                times = sorted(pool.map(fetch, range(600)))
            seconds = time.perf_counter() - start
            print(
                f"{concurrency} clients, {len(times)} reads, {len(times) / seconds:.1f} req/s, "
                f"p50 {times[299]:.1f}ms, p95 {times[569]:.1f}ms, "
                f"p99 {times[math.ceil(0.99 * len(times)) - 1]:.1f}ms",
                flush=True,
            )


if __name__ == "__main__":
    main()
