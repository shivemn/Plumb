# Hosting

## Persistent reports

Use **Save on device** to keep a browser copy of a report across tab
closures and server resets. Saved reports appear below the home form.
The copy includes the report as displayed, including AI prose if selected.
It is available in this browser profile until removed or evicted. Export
JSON for a portable backup. Shared URLs still require server storage.

The server uses SQLite under PLUMB_HOME by default. Compose mounts a
named volume there. For a durable shared PostgreSQL database, configure
`PLUMB_POSTGRES_URL` as a secret on the API and every worker. Use a
dedicated database with permission to create the plumb schema, a direct
connection and TLS for remote hosts. Do not put the URL in build arguments,
the repository or a CLI flag. Startup fails if the configured database
cannot be opened. Check `/api/health` for `"storage":"postgresql"` and
`"ready":true`. Keep one worker for the shared writer quota.

To run the full stack locally, set PLUMB_DB_PASSWORD to a random hex
value in the ignored .env file. Keep it stable across restarts.

```sh
docker compose -f compose.yaml -f compose.postgres.yaml build api
docker compose -f compose.yaml -f compose.postgres.yaml up -d --wait
```

The database has a named volume and no published port. Removing volumes
deletes data. Schedule database backups separately and test a restore to
another database. Leave PLUMB_RETENTION_DAYS unset or zero to keep jobs
indefinitely on self-hosted instances. The public blueprint retains the
advertised seven-day cleanup unless the operator changes the policy.
Changing storage starts a separate job history. Drain the old queue and
download reports before cutover. Reverting the URL reopens the previous
store if its volume still exists.

## Public host

The site is static and lives on GitHub Pages. The API (`plumb serve`, with
its worker) runs on Render's free plan from `render.yaml`.

## Why Render

Checked 20 November 2026:

- Hugging Face Spaces: new Docker Spaces need a paid plan; only static
  Spaces are free.
- Render: a free Docker web service with 512 MB and a tenth of a CPU, no
  card needed. It sleeps after 15 minutes without visitors and takes about
  a minute to wake, and its disk is wiped when it sleeps.
- Koyeb, Fly.io, Cloud Run and Oracle Cloud all ask for a card.

Plumb fits in Render's free size. Run in a container held to 512 MB and a
tenth of a CPU:

| Repo | Time |
|------|------|
| pallets/itsdangerous | 8 s |
| fastapi/full-stack-fastapi-template | 10 s |
| encode/httpx | 13 s |
| spring-petclinic/spring-petclinic-rest | 11 s |
| django/django | 156 s |

Memory peaked at 234 MB, on Django.

## Setting it up

1. Sign in at render.com with GitHub. No card is needed.
2. New, then Blueprint, then pick `shivemn/Plumb`. Render reads
   `render.yaml` and asks for two values:
   - `OPENROUTER_API_KEY`: a new OpenRouter key, used only by the server.
   - `GITHUB_TOKEN`: a fine-grained token with no permissions beyond
     public repositories (read-only). Without it, GitHub allows 60 requests
     an hour from Render's shared addresses, and issue and review facts
     go missing.
3. Apply. The first build takes a few minutes. The service's address looks
   like `https://plumb-api.onrender.com`; `/api/health` should answer.
4. Put that address in `HOSTED` in `web/assets/config.js`, and in
   `connect-src` in the content security policy at the top of
   `web/index.html`, `web/report.html` and `web/privacy.html`.

Render rebuilds the API only when the server's code changes
(`buildFilter` in `render.yaml`).

## What the free plan means for visitors

- The first visitor after a quiet spell waits about a minute. The site
  wakes the server as soon as the home page opens, and says so if a repo
  is pasted before it is up.
- Without external PostgreSQL, a reset can erase jobs. A pinned link
  offers to rerun the revision. Save on device keeps the exact copy in
  that browser. Gallery snapshots are served independently.
- The server writes at most `PLUMB_DAILY_REPORTS` reports a day with a
  free model. The public deployment allows 24 completed overviews per
  rolling day. The provider separately limits requests, including failed
  attempts. Replacing temporary job storage resets only Plumb's count.
  OpenRouter's own daily limit on free models still applies.
- The hosted writer uses `openrouter:openrouter/free`. The original
  `openrouter:nvidia/nemotron-3-ultra-550b-a55b:free` setting also selects
  this route for existing hosts. One short request covers the overview.
  An unusable answer or transient error can trigger one simpler request
  to OpenRouter. The retry prioritizes a small free model, with a free
  Gemma variant and the free router as alternatives. Each attempt has a
  25-second wall deadline. The retry receives a single observation. Plumb
  checks for shared terms, attributes the sentence to that observation and
  runs the same citation checks before accepting it.
  Authentication failures and rate limits stop the attempt immediately.
  The browser shows a local TextRank summary even without a host key.
  Exports and device saves include the summary visible at that time.

## Job recovery and limits

With PLUMB_RETENTION_DAYS set to a positive number the worker prunes
finished jobs older than that many days at startup and hourly. The blueprint
uses seven. Unset or zero keeps finished jobs while the database persists.
This controls job rows only. GitHub response files are reused for a day and
the model answer cache is separate. Treat PLUMB_HOME as application data.

The API exposes ready, worker_running and server_reports_left_today under
/api/health. A completed analysis is available under /api/jobs/{id}/analysis
even if optional writing is interrupted. The browser keeps a tab-scoped
copy for recovery. Pin report links and keep downloads for long-term use.
