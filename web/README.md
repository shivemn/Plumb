# web

The site at https://shivemn.github.io/Plumb/: a gallery of reports and a
page that draws each one. Plain HTML, CSS and JavaScript modules, with no
build step, so GitHub Pages serves this folder as it is.

- `index.html`, `assets/home.js`: paste a repo; repos with a report open at once,
  and recent reports are listed from `reports/index.json`
- `report.html`, `assets/report.js`: one report, from `reports/<owner>__<name>.json`
- `repos.toml`: the repos the gallery has reports for

Write the reports, then push; `.github/workflows/pages.yml` publishes the folder.

    cd core
    uv run plumb site build --force --no-github  # regenerate the code-only examples

To look at the site locally:

    # From the repository root, use two terminals
    python -m http.server -d web 8080
    cd core
    # Set PLUMB_ALLOWED_ORIGINS=http://localhost:8080 in the API environment
    uv run plumb serve

Or run `docker compose up --build`. Use http://localhost:8080.

The public model picker is restricted to free OpenRouter models. An operator
hosting their own copy can change `FREE_MODELS_ONLY` in `assets/config.js`
to allow paid providers and update the privacy notice accordingly.

Run the browser suite from the repository root with Chrome installed.

    npm install --prefix .plumb --ignore-scripts playwright-core@1.66.1
    npm install --prefix .plumb/a11y --ignore-scripts axe-core@4.14.1
    node scripts/browser.mjs

The tests serve local files through intercepted requests. No jobs or provider calls leave the browser.
