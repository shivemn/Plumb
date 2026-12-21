"""Publish a summary of a completed unseen run, checking the stored references independently."""

import json
from collections import Counter
from pathlib import Path
from statistics import median

from snapshots import BASE, CACHE, cases


def read(path: Path):
    return json.loads(path.read_text(encoding="utf8"))


def audit(tag, revision):
    rows = read(CACHE / f"{tag}.json")
    catalog = cases(True)
    assert len(rows) == len(catalog) == len({x[4] for x in catalog}) == 100
    assert not ({x[4] for x in catalog} & {x[4] for x in cases()})
    counts = Counter()
    table = []
    for row, (slug, lang, kind, _pattern, sha) in zip(rows, catalog, strict=True):
        folder = CACHE / slug.replace("/", "__")
        data = read(folder / f"{tag}.json")
        assert row["slug"] == slug and data["repo"]["commit"] == row["sha"] == sha
        assert not data["invalid"]
        assert data["analyzer_revision"] == revision
        facts = {f["id"]: f for f in data["facts"]}
        assert len(facts) == len(data["facts"])
        topics = Counter(f["topic"] for f in facts.values())
        calls = topics["calls"]
        rules = topics["rules"]
        flows = data["views"]["flows_traced"]
        multistep = any(
            f["topic"] == "calls" and f["statement"].count("→") >= 2 for f in facts.values()
        )
        for key, number in (
            ("paths", calls),
            ("rule items", rules),
            (
                "hops",
                sum(f["statement"].count("→") for f in facts.values() if f["topic"] == "calls"),
            ),
        ):
            counts[key] += number
        for key, flag in (
            ("kind", row["kind"] == kind),
            ("language", lang != "-" and row["language"]),
            ("topic", row["purpose"]),
            ("guide", row["tour"]),
            ("calls", calls),
            ("chain", multistep),
            ("rules", rules),
            ("workspace", topics["workspace"]),
            (
                "member imports",
                any(
                    f["topic"] == "workspace" and " imports from " in f["statement"]
                    for f in facts.values()
                ),
            ),
            ("api", topics["public_api"]),
            ("flows", flows),
            ("combined", calls and rules),
        ):
            counts[key] += bool(flag)
        tracked = set((folder / "files").read_text(encoding="utf8").splitlines())
        lines = {}
        for fact in facts.values():
            refs = fact["evidence"]
            for ref in refs:
                if ref["kind"] != "file":
                    continue
                counts["refs"] += 1
                path = ref["path"]
                assert path in tracked, (slug, path)
                if ref.get("start_line") is None:
                    continue
                if path not in lines:
                    content = (folder / "src" / path).read_bytes()
                    lines[path] = content.count(b"\n") + int(
                        bool(content) and not content.endswith(b"\n")
                    )
                assert 1 <= ref["start_line"] <= ref["end_line"] <= lines[path], (
                    slug,
                    ref,
                )
            if fact["topic"] == "calls":
                assert len(refs) == 2 * fact["statement"].count("→")
                for j in range(0, len(refs), 2):
                    assert refs[j]["path"] != refs[j + 1]["path"]
                    if j:
                        assert refs[j - 1]["path"] == refs[j]["path"]
            if fact["topic"] == "rules":
                assert len(refs) == 2 and refs[0]["path"] == refs[1]["path"]
        table.append((row["kind"], calls, rules, "yes" if topics["workspace"] else "–", flows))
    counts["median"] = median(r["depth"] for r in rows)
    print(tag, counts)
    print("Type mismatches", [(r["slug"], r["kind"]) for r in rows if not r["correct"]])
    return counts, table


def main():
    first, before = audit("unseen", 6)
    last, after = audit("followup", 7)
    catalog = cases(True)
    language_count = sum(c[1] != "-" for c in catalog)
    text = """# Plumb on 100 new GitHub projects

The [catalog](unseen.txt) is disjoint from the previous survey by repository and
commit. It excludes the regression, launch and confirmation sets by repository
name. We chose projects for coverage and assigned a language, a single primary
project type and a topic expression before scoring. Some projects have several
roles. The first pass measures performance on unseen projects. The second pass
checks fixes on the same snapshots and is subject to tuning bias.

## Results

| Measure | First pass | After fixes |
|---|---:|---:|
| Completed reports with Markdown, JSON and an offline summary | 100/100 | 100/100 |
"""
    for key, label in (
        ("kind", "Project type matches the catalog"),
        ("language", "Expected language present"),
        ("topic", "Topic expression in offline summary"),
        ("calls", "At least one cross-file path"),
        ("chain", "At least two linked calls in one path"),
        ("rules", "At least one conditional outcome or calculation"),
        ("combined", "Both a path and a decision or calculation"),
        ("workspace", "At least one matched workspace member"),
        ("member imports", "At least one import between workspace members shown"),
        ("flows", "At least one HTTP handler located"),
        ("api", "At least one public API fact"),
    ):
        n = language_count if key == "language" else 100
        text += f"| {label} | {first[key]}/{n} | {last[key]}/{n} |\n"
    for key, label in (
        ("paths", "Selected cross-file paths"),
        ("hops", "Individual calls in these paths"),
        ("rule items", "Selected decisions and calculations"),
        ("median", "Median distinct files cited in report text"),
        ("refs", "File references verified against paths and line bounds"),
    ):
        text += f"| {label} | {first[key]:,} | {last[key]:,} |\n"
    text += """
A path is a selected sequence of static calls. A route can be a single step.
A decision describes one branch inside a function. These counts do not measure
total runtime paths, business requirements or semantic accuracy. A topic
expression can match a project name alone. A valid link can point at the
wrong definition. The audit checks line bounds, distinct files on each hop,
continuity between hops and paired evidence for rules.

## Source review

- In Django, the admin formset helper calls modelformset_factory, which calls
  formset_factory. The paginator raises EmptyPage for numbers below one.
- Fiber's hasBodySource calls Buffer, which calls ReadRequest.
- Werkzeug exposed a link to an overload stub. The resolver now skips Python
  overload declarations when looking up an implementation.
- A bundled JavaScript asset in mdBook produced an irrelevant calculation.
  The scan skips minified filenames and dense JavaScript. In projects dominated
  by unsupported languages, helpers may still supply most of the examples.
- A benchmark server or a CI container can distract from a package's purpose.
  The follow-up filters auxiliary paths and checks more package entry points.

These are spot checks. A workspace match means at least one explicit member
was found. Plumb does not resolve every build system, method dispatch or
dynamic import. Results use public archives with history disabled. Symlinks
and files excluded from Git archives are absent. No downloaded project code
runs. The summaries use browser TextRank, with no hosted model evaluation.

## Reproduction

Use Node and the core Python environment. Keep the ignored .plumb/survey
directory across both runs. Run from the repository root. First use
[the frozen first-pass analyzer](https://github.com/shivemn/Plumb/commit/18a3a55f).

    python eval/snapshots.py --unseen
    python eval/survey.py unseen --unseen --refresh

Then use the revision containing these results and the same snapshots.

    python eval/survey.py followup --unseen --refresh
    python eval/unseen_results.py

## Pinned results

Both project types are listed. The remaining columns count selected paths,
decisions and calculations, workspace presence and HTTP handlers after fixes.

| Project | Language | Expected | First | After | Paths | Rules | Workspace | Routes |
|---|---|---|---|---|---:|---:|---|---:|
"""
    for case, initial, final in zip(catalog, before, after, strict=True):
        slug, language, expected, _, sha = case
        url = f"https://github.com/{slug}/tree/{sha}"
        row = (f"[{slug}]({url})", language, expected, initial[0], *final)
        text += "| " + " | ".join(map(str, row)) + " |\n"
    (BASE / "unseen-results.md").write_text(text, encoding="utf8")


if __name__ == "__main__":
    main()
