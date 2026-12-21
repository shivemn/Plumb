"""Compare Plumb's portable explanations on the same immutable source trees."""

import argparse
import concurrent.futures
import json
import re
import subprocess
import sys
import traceback
from unittest.mock import patch

from snapshots import BASE, CACHE, CASES

from plumb.baseline import baseline
from plumb.markdown import render_markdown
from plumb.pipeline import analyse_repo
from plumb.source import Checkout
from plumb.views import build_views


def analyse(task):
    case, tag, refresh = task
    slug, lang, kind, topic, *pin = case
    source = CACHE / slug.replace("/", "__")
    dest = source / (tag + ".json")
    sha = (source / "revision").read_text()
    if pin and sha != pin[0]:
        raise RuntimeError("wrong checkout " + slug)
    if dest.exists() and not refresh:
        return
    paths = (source / "files").read_text(encoding="utf8").splitlines()
    owner, name = slug.split("/")
    checkout = Checkout(owner, name, sha, source / "src")
    # The archives contain the tracked snapshot only. Do not manufacture history.
    with (
        patch("plumb.pipeline.fetch", return_value=checkout),
        patch("plumb.pipeline.is_shallow", return_value=True),
        patch("plumb.inventory.git", return_value="\0".join(paths)),
    ):
        analysis = analyse_repo(slug, source)
        report = baseline(analysis.facts, build_views(analysis))
        assert render_markdown(report).strip()
    files = {f.path: f.lines for f in analysis.files}
    bad = []
    for fact in report.facts:
        for ref in fact.evidence:
            if ref.kind == "file" and (
                ref.path not in files or (ref.end_line or 0) > files[ref.path]
            ):
                bad.append([ref.path, ref.end_line, files.get(ref.path)])
    data = report.model_dump(mode="json")
    data["invalid"] = bad
    dest.write_text(json.dumps(data), encoding="utf8")
    print(slug, kind, report.kind.value, len(report.facts), len(bad), flush=True)


def score(tag):
    script = """
    import {readFileSync} from 'node:fs';
    import {localSummary} from './web/assets/summary.js';
    const paths = JSON.parse(readFileSync(0,'utf8'));
    console.log(JSON.stringify(paths.map(p=>localSummary(JSON.parse(readFileSync(p,'utf8'))))));
    """
    paths = [CACHE / c[0].replace("/", "__") / (tag + ".json") for c in CASES]
    summaries = json.loads(
        subprocess.check_output(
            ["node", "--input-type=module", "-e", script],
            cwd=BASE.parent,
            input=json.dumps([str(p) for p in paths]).encode(),
        )
    )
    rows = []
    for (slug, lang, expected, pattern, *pin), path, summary in zip(
        CASES, paths, summaries, strict=True
    ):
        data = json.loads(path.read_text(encoding="utf8"))
        if pin and pin[0] != data["repo"]["commit"]:
            raise ValueError(slug)
        facts = {f["id"]: f for f in data["facts"]}
        claims = [c for section in data["sections"] for c in section["claims"]]
        assert claims and summary["claims"]
        assert all(
            c["fact_ids"] and all(i in facts for i in c["fact_ids"])
            for c in claims + summary["claims"]
        )
        refs = [
            e
            for c in claims
            for i in c["fact_ids"]
            for e in facts[i]["evidence"]
            if e["kind"] == "file"
        ]
        tour = [c for s in data["sections"] if s["id"] == "tour" for c in s["claims"]]
        intro = " ".join(c["text"] for c in summary["claims"])
        topics = set(facts[i]["topic"] for c in claims for i in c["fact_ids"])
        row = dict(
            slug=slug,
            sha=data["repo"]["commit"],
            kind=data["kind"],
            correct=data["kind"] == expected,
            language=lang == "-"
            or any(
                f["topic"] == "languages" and f" in {lang}," in f["statement"]
                for f in facts.values()
            ),
            purpose=bool(re.search(r"\b(?:" + pattern + ")", intro, re.I)),
            attributed=any(c["text"].startswith("The README says") for c in tour),
            depth=len(set(r["path"] for r in refs)),
            tour=len(tour),
            claims=len(claims),
            behavior=bool(topics & {"entry_points", "flow", "public_api"}),
            invalid=len(data["invalid"]),
            intro=intro,
        )
        rows.append(row)
    (CACHE / (tag + ".json")).write_text(json.dumps(rows, indent=2), encoding="utf8")
    for k in (
        "correct",
        "language",
        "purpose",
        "attributed",
        "depth",
        "tour",
        "claims",
        "behavior",
        "invalid",
    ):
        print(k, sum(row[k] for row in rows))
    for row in rows:
        if not row["correct"] or row["invalid"] or not row["language"]:
            print(row["slug"], row["kind"], row["invalid"], row["language"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tag", type=str)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--unseen", action="store_true", help="Use the disjoint second corpus")
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    assert re.fullmatch("[a-z0-9_-]+", args.tag)
    assert len(CASES) == len({c[0].lower() for c in CASES}) == 100
    with concurrent.futures.ProcessPoolExecutor(args.jobs) as pool:
        tasks = {
            pool.submit(analyse, (c, args.tag, args.refresh)): c[0]
            for c in CASES
            if (CACHE / c[0].replace("/", "__") / "revision").exists()
        }
        for task in concurrent.futures.as_completed(tasks):
            if task.exception():
                print("ERROR", tasks[task], file=sys.stderr)
                traceback.print_exception(task.exception())
    if len(tasks) != len(CASES) or any(t.exception() for t in tasks):
        raise SystemExit("Incomplete run")
    score(args.tag)
