"""Fetch bounded GitHub source snapshots without executing project code."""

import concurrent.futures
import re
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
CACHE = BASE.parent / ".plumb" / "survey"


def cases(unseen: bool = False) -> list[list[str]]:
    catalog = BASE / ("unseen.txt" if unseen else "survey.txt")
    result = [line.split() for line in catalog.read_text().splitlines() if line.strip()]
    if unseen:
        import json
        import tomllib

        prior = {c[0].lower() for c in cases()}
        prior.update(
            r["url"].split("github.com/")[-1].lower()
            for r in tomllib.loads((BASE / "repos.toml").read_text())["repo"]
        )
        for path in BASE.glob("*-answers.json"):
            prior.update(k.lower() for k in json.loads(path.read_text()))
        if any(row[0].lower() in prior for row in result):
            raise ValueError("Repository overlaps a previous evaluation")
    if len({r[0].lower() for r in result}) != len(result):
        raise ValueError("Duplicate repository")
    return result


CASES = cases("--unseen" in sys.argv)


def fetch(case):
    name, _, _, _, *pin = case
    assert re.fullmatch(r"[\w-]+/[\w.-]+", name) and ".." not in name
    ref = pin[0] if pin else "HEAD"
    folder = CACHE / name.replace("/", "__")
    folder.mkdir(exist_ok=True, parents=True)
    marker = folder / "revision"
    if marker.exists() and (not pin or marker.read_text() == ref):
        return
    root = folder / "src"
    url = f"https://codeload.github.com/{name}/tar.gz/{ref}"
    for attempt in range(3):
        try:
            paths = []
            total = 0
            with (
                urllib.request.urlopen(url, timeout=70) as response,
                tarfile.open(fileobj=response, mode="r|gz") as tar,
            ):
                sha = tar.pax_headers["comment"].strip()
                if not re.fullmatch("[a-f0-9]{40}", sha) or (pin and sha != ref):
                    raise ValueError("unexpected revision")
                for item in tar:
                    if not item.isfile():
                        continue
                    parts = item.name.split("/")[1:]
                    if not parts or any(
                        p.lower() in {"", ".", "..", ".git"}
                        or re.search(r"[:\\\x00-\x1f]", p)
                        or p.endswith((".", " "))
                        or Path(p).is_reserved()
                        for p in parts
                    ):
                        continue
                    total += item.size
                    if total > 500 * 1024**2 or len(paths) >= 20000:
                        raise ValueError("snapshot too large")
                    path = root.joinpath(*parts)
                    if not path.resolve().is_relative_to(root.resolve()):
                        raise ValueError("unsafe archive path")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with tar.extractfile(item) as source:
                        path.write_bytes(source.read())
                    paths.append("/".join(parts))
            (folder / "files").write_text("\n".join(sorted(paths)), encoding="utf8")
            marker.write_text(sha)
            print(name, len(paths), total, flush=True)
            return
        except Exception as exc:
            print("retry", name, str(exc)[:160], flush=True)
            time.sleep(2**attempt)
    return name


if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        failed = list(filter(None, pool.map(fetch, CASES)))
    if failed:
        raise SystemExit(f"Failed: {failed}")
