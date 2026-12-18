# Launch evaluation

I selected public repositories outside the 15 development fixtures and
recorded expectations directly from pinned source before each first run.
The second batch was selected after fixing the first batch. This is an
independent source comparison by the implementer. There was no external
human judging or random sampling.

Each repository contributes one exact check each for kind, HTTP route list
and store names. Where specified, one further check covers a command in
the named manifest or the complete public symbol list. Empty route and
store lists are negative checks. The API keys exclude underscore-prefixed
names. HTTPcore's expected exports come from its literal Python __all__.
The two database drivers for the Docker example are alternatives selected
by [configuration](https://github.com/docker/getting-started-app/blob/6b025fc53bc7b9bef435d6b09bcd1da5a871c9cc/src/persistence/index.js).
Results measure these checks only. They cannot estimate AI claim accuracy
or generalize to arbitrary repositories.

## First run on six projects

Answer SHA-256 `5d44f1f83cf935b9e913847d752f7a3dfd98e6bc60eebe433c716247b98f3ff4`

| Project | Checks | Differences |
|---|---:|---|
| [pallets-eco/blinker](https://github.com/pallets-eco/blinker/blob/c3364059663df1ddce32799d6b1922af89a345f6/src/blinker/__init__.py) | 4/4 | None |
| [docker/getting-started-app](https://github.com/docker/getting-started-app/blob/6b025fc53bc7b9bef435d6b09bcd1da5a871c9cc/src/index.js) | 2/3 | stores expected `['SQLite', 'MySQL']`, found `['MySQL']` |
| [pypa/pipx](https://github.com/pypa/pipx/blob/18a5e3e6cb4ec6ae324c8f703ec9c4b46f014b45/pyproject.toml) | 4/4 | None |
| [octocat/Hello-World](https://github.com/octocat/Hello-World/blob/7fd1a60b01f91b314f59955a4e4d4e80d8edf11d/README) | 2/3 | kind expected `docs`, found `unknown` |
| [expressjs/generator](https://github.com/expressjs/generator/blob/a1f384101a59cbade670e09b4d6f267c0759e9f1/package.json) | 2/4 | kind expected `cli`, found `service`, routes expected `[]`, found `['GET /', 'GET /']` |
| [pypa/sampleproject](https://github.com/pypa/sampleproject/blob/621e4974ca25ce531773def586ba3ed8e736b3fc/pyproject.toml) | 4/4 | None |

18/22 checks passed.

After adding SQLite driver recognition, extensionless README detection
and filtering top-level JavaScript scaffolding, the same checks passed
22/22. These are now regression examples.

## First run on three additional projects

Answer SHA-256 `17dbfdf5b86dfe02dc01c34ce30cf1d67c2d7604187edb0634a6fcba571f1d29`

| Project | Checks | Differences |
|---|---:|---|
| [pypa/build](https://github.com/pypa/build/blob/08032d3deef6af44d9330509904b76b2a718a5b8/pyproject.toml) | 4/4 | None |
| [encode/httpcore](https://github.com/encode/httpcore/blob/10a658221deb38a4c5b16db55ab554b0bf731707/httpcore/__init__.py) | 4/4 | None |
| [jshttp/mime-types](https://github.com/jshttp/mime-types/blob/3a1187ee21388efe46b916d4991589d595bcb26c/index.js) | 2/4 | kind expected `library`, found `small`, api expected `['charset', 'charsets', 'contentType', 'extension', 'extensions', 'lookup', 'types']`, found `[]` |

10/12 checks passed.

The remaining failure was a small npm library. Plumb skipped its API
because the project had fewer than 300 source lines. After recognizing
named CommonJS exports and checking package entry points before keeping
that classification, the retest passed 12/12. Across both batches the
first attempts passed 28/34 checks. All nine repositories have since
informed changes and belong to the regression suite.

## Local load and restart

Docker Desktop on Windows, Linux containers, PostgreSQL 16, one API, one
worker, no model key. The load driver ran on the host with an uncapped local
Docker engine while other development checks ran. This run used the original
six project pins and preceded the last detector changes. Each submission
group requested a public commit eight times. The driver validates the hash
of each complete analysis, fact set and view, plus job and health states.

48 requests with 16 clients created six jobs in 0.67 s. All six completed
within 81.88 s from the start, including GitHub network time. Each read
stage issued 600 requests, evenly mixing health, job, analysis, facts and
views. All 1,800 reads passed.

| Clients | Requests/s | Median ms | p95 ms | p99 ms |
|---:|---:|---:|---:|---:|
| 1 | 30.3 | 18.2 | 127.6 | 183.4 |
| 8 | 52.2 | 113.8 | 441.1 | 647.8 |
| 32 | 55.2 | 248.3 | 1022.1 | 1167.0 |

All 18 response hashes matched after removing and recreating the three
containers with named volumes intact. A previously submitted Chrome job
retained its ID and exports. The measurements are a short local run, not a
production soak, a backup restore, or capacity guarantees for hosted hardware.
At 32 clients, throughput barely improved and queueing increased substantially.

## Reproduce

Run from the root with a fresh [PostgreSQL Compose project](../../docs/hosting.md#persistent-reports)
and no optional model credentials. Use a separate project name to avoid
interrupting an existing installation. The load script only addresses loopback.

```sh
cd core
uv sync --locked
uv run python ../eval/launch.py
uv run python ../eval/launch.py --confirmation
uv run python ../eval/load.py
cd ..
docker compose -f compose.yaml -f compose.postgres.yaml down
docker compose -f compose.yaml -f compose.postgres.yaml up -d --wait
cd core
uv run python ../eval/load.py --verify-restart
```
