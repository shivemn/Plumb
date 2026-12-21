# Evaluation

Plumb's accuracy is measured against repos whose right answers are
written down by hand before Plumb runs on them.

`repos.toml` lists the repos. Each gets a folder under `answers/` with an
answer key covering:

- what kind of repo it is
- the services, databases and outside services it uses (service repos)
- the main modules and what each is for
- the setup and test commands
- things a report must not claim

Scores to track on every change:

- **Claim precision:** share of kept claims that are correct.
- **Recall:** share of answer-key items the report covers.
- **Removal rate:** share of model claims the verifier dropped.

The pinned repositories are regression examples. All have informed detector
development. Route identities are snapshots of previous extraction and
complement the manual counts. Missing repositories, keys, modules and
changed method/path sets cause a failing exit status. Use new, unseen
repositories to estimate generalization.

## Cross-language survey

The [100-project comparison](survey-results.md) includes pinned source revisions,
per-project results, sampling limits and instructions for running the checks locally.

## Launch checks

The [source-based evaluation](results/launch.md) records first-pass results and retests
on two additional sets. Run `uv run python ../eval/launch.py` and
`uv run python ../eval/launch.py --confirmation` from core. Run the local
load check only on a separate, empty Compose project with its model disabled.

## Running it

    cd core
    uv run python ../eval/run.py          # analysis checks: kind, routes, stores, modules

Claim precision needs a person. Write a report, then judge
each kept claim against the facts and source lines it cites:

    uv run plumb report encode/httpx --out ../eval/results/httpx.report.json
    uv run python ../eval/judge.py ../eval/results/httpx.report.json
    uv run python ../eval/judge.py --summary   # writes results/precision.md

Judgments are saved to `judgments/` as you go, so judging can stop and
carry on later. Each filename is the SHA-256 of the canonical report JSON.
Changing the evidence, analyzer revision or prompt revision starts a new review.
Historical judgments keyed only by claim text remain separate. Add
`--model provider:model` to the report command to evaluate model prose.

## Second 100-project evaluation

See [the separate pinned corpus and results](unseen-results.md) for the
first pass, follow-up checks, sampling limits and reproduction instructions.
