# Plumb

Find the first file to read in an unfamiliar repository. Plumb maps
dependencies, follows requests and links observations to their sources.
The core report works without an account or a model key.

[Open the site](https://shivemn.github.io/Plumb/) ·
[See Plumb explained](https://shivemn.github.io/Plumb/report.html?r=shivemn__Plumb) ·
[Read the method](docs/design.md)

## Try it

**In a browser** open a dated example or paste a public GitHub repository
into the main form. A fresh run requests the default branch. To pin a
revision, paste a GitHub commit URL. You can read and export the analysis
while an optional AI explanation is being written.

**On your machine** start the site and API with `docker compose up --build`.
Visit http://localhost:8080. Compose keeps job data in a named volume.
For just the CLI use Python 3.12, Git and [uv](https://docs.astral.sh/uv/).

```sh
cd core
uv sync --locked
uv run plumb report .. --no-github
```

This creates JSON and Markdown for your checkout. Tracked edits are
labeled local to avoid pointing to different remote lines. Untracked files
are excluded. For reproducible runs use a clean checkout or a public
GitHub repository with `--commit <sha>`.

## Keeping reports

Choose **Save on device** on a report, then reopen it from the home page.
The local copy survives a server reset. Export JSON for a separate backup.
Self-hosters can keep SQLite on a named volume or configure
[PostgreSQL](docs/hosting.md#persistent-reports) across deployments.

## Reading the report

- **Code map** shows source folders and file sizes. Select a folder to
  inspect its imports and open individual files at the analyzed commit.
- **System architecture** shows services, containers, storage and dependencies.
  Dotted links are inferred. A layered import path requires a continuous pair of
  resolved imports through presentation, logic and data files identified by name.
  Module views show the most connected files and direct imports in each direction.
- **Issues & security** shows mutual imports and up to four recently updated
  issues and four published advisories from GitHub. New analyses request these
  public lists without credentials. Select **Check GitHub** in a saved report
  or example. Live results stay separate from the commit snapshot and exports.
  Verify affected versions in the linked advisory. An empty list does not
  establish that a revision is secure.
- **Dependency versions** checks exact releases against [OSV](https://osv.dev/)
  when you choose **Check versions**. Your browser sends ecosystem, package name
  and version, including candidate upgrades. This requires no API key. The JSON
  report contains the source inventory. The results are live and can change.
  Select a match to see the manifest or lockfile, advisory and remediation.
- **File guide** lets you filter source paths, README sections, build files,
  package declarations, test locations and workflows. Starting files are
  suggestions based on filenames. Open any link to inspect the exact revision.
  The guide samples large projects and works even without a language parser.
- **Cross-file calls** pairs each call site with its destination. Follow the
  links to check the arguments and read the implementation.
- **Decisions and calculations** shows selected conditions, early returns,
  exceptions and formulas alongside their function definitions. Use these
  examples to investigate business rules. They can also describe utility code.
- **Workspace packages** lists matched member manifests and internal dependencies.
  Plumb reads root npm/Yarn, pnpm, Cargo, uv, Go and Maven declarations.
- **Beginner** follows a handler or public API into its implementation.
- **Developer** adds test pointers and frequently changed files.
- **Architect** connects components with evidence. Dotted links are inferred.
- **Ask Plumb** finds matching facts locally and quotes observations.
- **Impact** follows reverse imports including tests. Runtime dependencies
  and dynamic imports can be missing.
- **Compare** submits another job for an earlier SHA of the same repository.
  Review changes to routes, public signatures, components and imports.
- On mobile, open **Save & export**. Save Markdown or JSON, use the print dialog to save PDF, or copy a link.
  Job URLs can expire. Downloads remain available offline.

## Reviewing dependency use

In **Issues & security**, open **Inspect versions and sources** to see
evidence offline. Choose **Check versions** for current version matches.
Expand a match for its import line, call sites, example caller chains,
declaration, update guidance and related tests when available. The code,
paths, symbols and test names stay out of OSV requests.

- **Direct call** shows a call through an imported name. Each step opens
  the analyzed revision. Up to three preceding calls are shown.
- **Import only** means Plumb found an import without resolving a direct call.
- **Version uncertain** means several versions are pinned for the package in
  one project. Check the actual resolution before attributing a call to one.
- **Lockfile parent found** identifies a package that declares the dependency
  by name. Verify the selected version in that branch. Parent evidence
  covers npm locks, uv, Poetry, Cargo and Composer.
- **No import observed** and **Not traced** do not rule out use.

### Function checks

After a version match Plumb compares the saved call targets locally with
each advisory's package-specific function metadata. The comparison uses
the original qualified name when an import was renamed. OSV receives no
additional requests for this step. See the [OSV schema](https://ossf.github.io/osv-schema/),
[Go symbols](https://go.dev/security/vuln/database#schema) and
[RustSec function paths](https://docs.rs/rustsec/latest/src/rustsec/osv/advisory.rs.html).

- **Listed function called** links to a static call matching a structured
  symbol. Verify the overload, platform, caller and input conditions.
- **Possible listed call** uses a namespace inferred from a broad import.
  Verify the binding in your build before attributing it to the package.
- **Call mentioned in text** links to a qualified identifier quoted in the
  advisory. This can describe a workaround, so review the original record.
- **No listed call observed** applies only to the retained examples.
  **No function information** means there was no usable list or matching
  qualified reference. Neither result clears the version warning.

| Language | Version evidence | Common source evidence |
| --- | --- | --- |
| Java | Maven or Gradle | Class imports, static imports, constructors and methods |
| C# | NuGet packages.lock.json | Namespace imports, aliases, static calls and constructors |
| Rust | Cargo.lock or exact Cargo.toml pins | Crate paths, grouped imports and aliases |
| PHP | Composer | PSR-4 prefixes from composer.lock, class and function imports |
| Ruby | Gemfile.lock | Literal require statements and matching constants |
| Python, JavaScript, TypeScript, Go | Python pins, npm ecosystem pins or go.mod | Import aliases and qualified calls |

Package names and code namespaces can differ. Plumb uses conventions and
selected mappings, skips ambiguous bindings and marks broad namespace
inferences. The new languages support same-file wrapper examples when
the caller and callee can be identified. Cross-file callers remain limited
to the existing Python, JavaScript, TypeScript and Go resolvers.
Source tracing uses the nearest matching project folder and the same source
sample as the call examples. It retains up to 12 sites per package group
and 600 overall. Import-to-distribution aliases are best effort. Dynamic
imports, callbacks, re-exports, platform markers and runtime dispatch can
leave gaps. Plumb never executes the analyzed project. A static name match
cannot establish whether the affected behavior runs in a deployment.

## What the dependency check covers

Plumb reads npm lockfiles (including common pnpm and Yarn formats), Python pins
and uv, Poetry and Pipenv locks, Cargo, Go module requirements, Composer, Maven,
Gradle, NuGet lockfiles and RubyGems locks. It checks exact versions only.
Conditional, test, development or indirect dependencies may never be deployed.
A manifest pin is a declaration. A lockfile shows a resolution. Neither proves
that the code is installed, reachable or exploitable.

The inventory prioritizes lockfiles, then checks manifests. It is bounded to
160 files, 4 MiB per file, 16 MiB total and 2,000 recorded releases with paths.
Custom registries, workspace aliases, platform overrides and unsupported formats
can leave gaps. OSV matches public package identities. Verify the origin when
a private package shares a public name. Plumb never runs package managers.

The browser uses [OSV batch queries](https://google.github.io/osv.dev/post-v1-querybatch/).
It opens up to 40 advisory records, considers up to eight higher numeric fixes
per release and rechecks up to 200 candidates against OSV. Complex versions,
missing details and partial results may require manual review. A proposed
release still needs a compatibility check, lockfile refresh and project tests.
Rerun the check on the updated commit. No matches is not a security guarantee.

## How analysis works

Plumb reads source without executing the target application. Python, Java,
JavaScript and TypeScript have the deepest support. Express tracing follows
direct handlers, aliases and local exports, including re-exports and imports
from uniquely named JavaScript workspace packages. Go detection covers executable
main functions and references to exported functions in local modules.

The call examples follow selected JavaScript, TypeScript, Python and Go
functions across files. Each report shows up to ten paths of up to three
calls each. The decision scan also covers Java. The extra scan samples up
to 350 files within 5 MiB, skipping files above 192 KiB. Dynamic dispatch,
reflection, generated code and custom build resolution can leave gaps.
Workspace discovery covers common glob patterns and does not run a build
or infer every dependency. Language inventory, history and configuration
detection also work on mixed-language repos.

The optional model receives selected facts. The verifier checks citation
IDs, paths, numbers, known technology names and common contradictions.
AI interpretation can still be wrong. Inspect the cited code for decisions.

## Layout

| Folder   | What it holds |
|----------|---------------|
| `core`   | Python analysis pipeline, verifier and command-line tool |
| `miner`  | Notes on a possible future Go miner |
| `web`    | The site: repo box, job progress, report page and privacy page, published to GitHub Pages |
| `schema` | JSON Schema shared by the Python, Go and TypeScript parts |
| `eval`   | Test repos and hand-written answer keys |
| `docs`   | Design notes, provider notes and roadmap |

## Development

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/).

```
cd core
uv sync
uv run pytest
uv run plumb analyse pallets/click        # or a GitHub URL, or a local folder
uv run python ../eval/run.py              # analyse and score the evaluation repos
```

To request a model-written report, choose a provider explicitly.

```
export OPENROUTER_API_KEY=...                         # free account at openrouter.ai
uv run plumb report pallets/click --dry-run           # see the prompts and their size first
uv run plumb report pallets/click --model openrouter:openai/gpt-oss-120b:free
```

| Provider | Model option | Key |
|----------|--------------|-----|
| Anthropic | `anthropic:claude-opus-5-5` | `ANTHROPIC_API_KEY` |
| OpenRouter | `openrouter:<model>`; free ones end in `:free` | `OPENROUTER_API_KEY` |
| Groq | `groq:<model>` (free tier) | `GROQ_API_KEY` |
| Google Gemini | `gemini:<model>` (free tier for Flash) | `GEMINI_API_KEY` |
| OpenAI | `openai:<model>` | `OPENAI_API_KEY` |
| Ollama, on your machine | `ollama:<model>` | none |

This writes `click.report.json` and `click.report.md`. The key is read
from the environment and only sent to the provider. If your Anthropic key
is not scoped to one workspace, also set `ANTHROPIC_WORKSPACE_ID`.

`plumb analyse` writes `<repo>.facts.json`: what kind of repo it is, the
services it runs, the databases, queues and outside services it uses, the
settings it reads, its routes, commands and consumers, how a request moves
from route handler to the database, a library's public API, which parts of
the code use which, hot spots, files that change together, starter issues
and how long pull requests wait for review. Every fact cites the files,
lines, commits or issues it came from. Set `GITHUB_TOKEN` to read issues
and pull requests past GitHub's limit of 60 requests an hour, or pass
`--no-github` to skip them.

To run the web API, with its worker, on your machine:

```
uv sync --extra server
uv run plumb serve                     # http://127.0.0.1:8000/api/docs
curl -X POST localhost:8000/api/jobs -H 'content-type: application/json' \
     -d '{"repo": "pallets/click"}'
```

Or the whole thing, site included, in Docker: `docker compose up`, then
open http://localhost:8080. The included Render blueprint targets the free plan.
[docs/hosting.md](docs/hosting.md) has the setup.

Visitors need no model key. The browser uses TextRank to select related,
source-linked observations for an immediate summary. The public worker
requests a short overview from OpenRouter's free router while its shared
quota lasts (`PLUMB_DAILY_REPORTS`, 24 on the public host, 6 by default). If verified sentences
come back, they replace the local summary automatically. The rest of the
report stays available throughout. Advanced writing options let readers
request longer reports with an optional personal key.

## Licence

MIT. See [LICENSE](LICENSE).

See the [load and accuracy results](eval/results/launch.md) and [release checks](docs/release.md) for the browser and Docker tests.
