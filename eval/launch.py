"""Score source-reviewed repositories separately from the development fixtures."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from plumb.entrypoints import EntryKind
from plumb.pipeline import analyse_repo
from plumb.system import Role
from plumb.views import build_views

KEY = Path(__file__).with_name("launch-answers.json")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", type=Path, help="local clean clones named after each project")
    parser.add_argument("--workdir", type=Path, default=Path.home() / ".plumb" / "launch")
    parser.add_argument("--confirmation", action="store_true")
    args = parser.parse_args()
    answers = KEY.with_name("confirmation-answers.json") if args.confirmation else KEY
    digest = hashlib.sha256(answers.read_text("utf-8").encode()).hexdigest()
    print(f"Answer SHA-256 `{digest}`\n")
    print("| Project | Checks | Differences |\n|---|---:|---|")
    total = passed = 0
    for project, key in json.loads(answers.read_text("utf-8")).items():
        name = project.split("/")[-1]
        ref = str(args.local / name) if args.local else "https://github.com/" + project
        result = analyse_repo(ref, args.workdir, commit=key["commit"])
        actual = {
            "kind": result.decision.kind.value,
            "routes": sorted(e.name for e in result.entry_points if e.kind is EntryKind.HTTP),
            "stores": sorted(p.name for p in result.system.of(Role.STORE)),
        }
        if "api" in key:
            actual["api"] = sorted(row.name for row in build_views(result).api)
        if "command" in key:
            commands = [
                e.name
                for e in result.entry_points
                if e.kind is EntryKind.COMMAND and e.path == key["source"]
            ]
            actual["command"] = key["command"] if key["command"] in commands else commands
        errors: list[str] = []
        for field, prediction in actual.items():
            truth = key[field]
            if prediction != (sorted(truth) if isinstance(truth, list) else truth):
                errors.append(f"{field} expected `{truth}`, found `{prediction}`")
        count = len(actual)
        correct = count - len(errors)
        passed += correct
        total += count
        url = f"https://github.com/{project}/blob/{key['commit']}/{key['source']}"
        print(f"| [{project}]({url}) | {correct}/{count} | {', '.join(errors) or 'None'} |")
    print(f"\n{passed}/{total} checks passed.")
    return int(not total or passed != total)


if __name__ == "__main__":
    raise SystemExit(main())
