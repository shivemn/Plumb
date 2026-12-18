# Release checks

From the repository root, use a clean checkout, Chrome, Node 24, Docker
Compose and uv. Run the following checks before publishing.

```sh
cd core
uv sync --locked
uv run ruff check . ../eval
uv run ruff format --check . ../eval
uv run pyright
uv run pytest tests ../eval/test_gate.py
uv run plumb schema
git diff --exit-code ../schema
uv run python ../eval/run.py
uv run python ../eval/launch.py
uv run python ../eval/launch.py --confirmation
cd ..
npm install --prefix .plumb --ignore-scripts playwright-core@1.66.1
npm install --prefix .plumb/a11y --ignore-scripts axe-core@4.14.1
node scripts/browser.mjs
docker compose build api
docker compose up -d --wait --wait-timeout 120
node scripts/live.mjs
docker compose down
```

The browser suite simulates provider errors and uses the seven examples.
It checks the homepage, a report and privacy page with axe in both themes.
These automated checks cover a subset of WCAG and complement user testing.
The live suite checks the running API and worker through real HTTP. It
submits [MarkupSafe 3.0.2](https://github.com/pallets/markupsafe/blob/28ace20b140d15c083e1cbc163ee6b7778ba098c/src/markupsafe/__init__.py)
and checks the kind, absence of HTTP routes, four named exports, their
source file, both downloads, rejection of a missing fact and reloading a
pinned link. A previously completed commit can be served from the database.
Use a fresh Compose project name for an uncached test. Keep credentials
unset for the local no-key run.

After Pages and the API have both deployed, run
`node scripts/live.mjs --hosted` to exercise the public site. This submits
one public commit and may use a server explanation from the daily quota.
Check the writer status in the output. A provider outage or exhausted
quota must still leave a readable analysis. A successful fallback alone
does not establish that a live model returned usable prose.

## Before broad promotion

- Ask five first-time readers to locate a starting file, explain one
  dependency using a source and find a test command. Record completion
  time and confusion separately. Aim for four unaided successes within
  two minutes each.
- Use unseen repositories with independently recorded answers for new
  accuracy estimates. Keep the pinned regression results separate.
- Check worker readiness, queue growth, disk usage, retention and provider
  quota. Keep one worker per SQLite deployment. Download important reports
  before replacing an ephemeral instance.
