# briefcam-automation

> ## Latest run: [open the live report](https://milestone.dvir-levy.dev)
>
> [![pages workflow](https://github.com/DvirLevy/milestone-assignment/actions/workflows/pages.yml/badge.svg?branch=main)](https://github.com/DvirLevy/milestone-assignment/actions/workflows/pages.yml)
> &nbsp; [All runs](https://github.com/DvirLevy/milestone-assignment/actions/workflows/pages.yml)
>
> The report is redeployed after every merge to `main`, so it always shows the most recent run
> (overview, reports, coverage, logs, screenshots, introductions). The badge shows whether that
> run's tests passed. These links only work once GitHub Pages is enabled and the workflow has run
> once on `main`; see [GitHub Pages](#github-pages-tabbed-artifact-site).

Automation solution for the BriefCam RMS home assignment: a Python framework (API client, Selenium
UI, configuration, logging, reporting) and, on top of it, the assignment tasks.

> **Status: Tasks 1-8 implemented; final verification complete; sample artifacts included.** Tasks are built one at a time. This README documents only what exists. See
> [Implementation status](#implementation-status).

## Implementation status

| Area | Status |
|---|---|
| Config, logging, errors, HTTP client, response validation, browser factory, screenshots | Implemented and unit-tested |
| Headless Chrome start/stop through Selenium Manager | Validated locally (macOS, Chrome 158) |
| Task 1: Rick and Morty client, models, selection, introductions, `main` | Implemented; run against the live API |
| Task 2: unit tests (mocked HTTP) and live API tests | Implemented; passing |
| Task 3: Selenium image test and `CharacterImagePage` | Implemented; passing locally and in Docker |
| Task 4: Docker image | Built and run locally as linux/amd64 under emulation on Apple Silicon (see [Docker](#docker)); not yet run in CI |
| Task 5: quality gate (`tools/quality_gate.py`) | Implemented; unit-tested; run against real reports |
| Task 5: GitHub Actions workflow | Written and linted with actionlint; its steps were replayed locally with the same docker/gate commands. **Not yet run on GitHub.** |
| Task 6: Terraform for Azure Container Instances | Written; `fmt -check`, `init -backend=false`, `validate` pass (pinned Docker image). **Never planned, applied or deployed.** |
| Task 7: cleanup CLI (`tools/cleanup`) | Implemented and unit-tested; run against `examples/azure_resources.json`. **Deletion is simulated only; no Azure API is ever called.** |
| Extra: GitHub Pages site (`.github/workflows/pages.yml`, `tools/pages/`) | Site builder implemented, unit-tested (26 tests) and viewed in headless Chrome against a real run's artifacts. Workflow written and linted with actionlint. **Never run on GitHub; Pages was not enabled or deployed.** |
| Extra: result email (Notification job, `notify` in `pages.yml`, `tools/notify/build_email.py`) | Email renderer implemented and unit-tested (22 tests); both variants viewed in headless Chrome (the failing one from a synthetic report). Job written and linted with actionlint. **Never run on GitHub; no email was ever sent and the third-party action was not executed.** |
| Task 8: `docs/troubleshooting.md` | Written. An analysis and a proposed plan only: the metrics and the two alerts are proposals, no monitoring exists |

## Architecture

```text
 tests/ (unit | api | ui)  ──►  fixtures (conftest.py)
                                     │
         ┌───────────────────────────┼─────────────────────────┐
         ▼                           ▼                         ▼
   api/http_client.py        ui/browser_factory.py       config.py (Settings)
   (Session, retries)        (Chrome, headless)          logging_config.py
         │                           │                   exceptions.py
         ▼                           ▼
   api/rick_and_morty_client.py   ui/pages/character_image_page.py
   (endpoints, pagination)        (locators, waits, load check)
         │
         ▼
   services/ (selection, location, introductions, character_service)  ◄── main.py
   models/ (Character, Episode)   validators/response.py   utils/screenshots.py
```

- **Business logic** (`services/`) is pure where possible: selection takes plain data and an
  injected `random.Random`; the location comparison uses `location.url` and returns
  `SAME`, `DIFFERENT` or `UNDETERMINED` (two unknown locations are never `SAME`).
- **HTTP transport** (`HttpClient`) knows nothing about the Rick and Morty API: it handles the
  pooled session, timeouts and bounded retries. API-specific clients (Task 1) sit above it.
- **Validation** (`validators/response.py`) turns status codes and JSON into domain errors
  (`NotFoundError`, `ResponseValidationError`) and validated Pydantic models.
- **Browser** instances are created per test by `BrowserFactory` and always quit in fixture teardown.
- **Config** is one validated, immutable `Settings` object; invalid values fail at startup.

### System overview

Solid boxes exist and were exercised locally. Dashed boxes are **proposed**, not built.

```mermaid
flowchart LR
    dev["Developer push, PR or manual run"] --> gha

    subgraph gha["GitHub Actions (written and linted, not yet run on GitHub)"]
        direction TB
        v["validate: ruff check and format"] --> b["build image: tags sha and run id"]
        t["terraform: fmt, init -backend=false, validate"]
        b --> r["run tests in container"]
        r --> g["quality gate: tools/quality_gate.py"]
        g --> u["upload artifacts (always)"]
        u --> c["cleanup container and image (always)"]
    end

    r --> img["Docker image: Python, pinned Chrome and driver, uid 1000"]
    img --> app["briefcam_automation: API client, services, Selenium page object"]
    app --> api[("rickandmortyapi.com")]
    app --> art["artifacts: JUnit, HTML, coverage, logs, screenshots, introductions"]
    art --> g

    subgraph az["Azure (Terraform validated only, never applied)"]
        direction TB
        tf["terraform: resource group, ACI, tags"]
        res[("examples/azure_resources.json")]
        cli["tools/cleanup CLI: dry-run default, simulated deletion"]
        res --> cli
    end

    tf -. "same metadata contract" .- cli
    img -. "proposed: registry push" .-> tf
    art -. "proposed: persist artifacts" .-> store[("Azure Files or Blob")]
    tf -. "proposed: remote state" .-> st[("Azure Storage backend")]
    style store stroke-dasharray: 5 5
    style st stroke-dasharray: 5 5
```

Data flow for one run: the application selects an eligible episode, retrieves two characters, writes
`characters_introduction.txt`, and the Selenium test opens one character's image URL, checks that it
is really loaded and saves an element screenshot. Pytest writes the JUnit, HTML and coverage reports.
The quality gate reads only the JUnit report and pytest's exit code.

## Project structure

```text
src/briefcam_automation/
├── api/                      # http_client.py (transport), rick_and_morty_client.py
├── models/                   # character.py, episode.py (Pydantic v2)
├── services/                 # selection, location, introductions, character_service
├── ui/                       # browser_factory.py, pages/character_image_page.py
├── validators/response.py    # ensure_status, parse_response
├── main.py                   # CLI: python -m briefcam_automation.main
├── utils/                    # sanitize.py (secret redaction), screenshots.py
├── config.py  exceptions.py  logging_config.py
tests/{unit,api,ui}/ + conftest.py
.env.dev  .env.test           # committed, non-secret
tools/quality_gate.py         # CI quality gate (standard library only)
tools/cleanup/                # cli.py expiration.py resources.py deletion.py
tools/pages/build_site.py     # builds the tabbed Pages site from artifacts/ (standard library only)
tools/notify/build_email.py    # renders the success/failure result email (standard library only)
examples/azure_resources.json # sample resource metadata for the cleanup CLI
terraform/                    # main.tf variables.tf outputs.tf versions.tf .terraform.lock.hcl
.github/workflows/{automation,pages}.yml
Dockerfile  .dockerignore
pyproject.toml  requirements.txt  requirements-dev.txt  .python-version
```

`docs/troubleshooting.md` holds the flaky-pipeline analysis (Task 8).

`docs/transcription.md` is an export of the AI-assisted conversation this repository was built in (the assignment allows AI tools). It was generated from the session log, so it is not edited, and it leaves out tool output and Claude's internal reasoning. Local paths and the author's email are redacted.

## Technology stack

Python 3.12, pytest, pytest-cov, pytest-html, Selenium 4 (Selenium Manager), requests, Pydantic v2,
pydantic-settings, `responses` (HTTP mocking in unit tests), Ruff. Versions are pinned in
`requirements*.txt`. Reports: JUnit XML, self-contained HTML, coverage (Allure was deliberately not used).

## Setup

Prerequisites: Python 3.12, Google Chrome.

```bash
python3.12 -m venv .venv            # e.g. ~/.pyenv/versions/3.12.x/bin/python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pip install -e . --no-deps          # editable install, no sys.path hacks
```

## Configuration

Settings load from `.env.<env>`, then `.env.<env>.local` (git-ignored), and are overridden by real
environment variables. Select the environment with `--env` (pytest) or `AUTOMATION_ENV` (default `dev`).
`.env.dev` runs a visible browser; `.env.test` runs headless. Never put secrets in committed files.

| Variable | Default | Meaning |
|---|---|---|
| `AUTOMATION_API_BASE_URL` | `https://rickandmortyapi.com/api` | API base URL |
| `AUTOMATION_HTTP_CONNECT_TIMEOUT` / `_READ_TIMEOUT` | `5` / `30` s | Request timeouts |
| `AUTOMATION_HTTP_MAX_RETRIES` | `3` | Bounded retries (429, 500, 502, 503, 504, connection errors; never other 4xx) |
| `AUTOMATION_HTTP_BACKOFF_FACTOR` / `_BACKOFF_MAX` | `0.5` / `30` | Retry backoff |
| `AUTOMATION_MIN_EPISODE_CHARACTERS` | `30` | Eligible-episode threshold (used from Task 1) |
| `AUTOMATION_RANDOM_SEED` | unset | Seed for reproducible random selection |
| `AUTOMATION_HEADLESS` | `true` | Headless Chrome |
| `AUTOMATION_WINDOW_WIDTH` / `_HEIGHT` | `1920` / `1080` | Browser window |
| `AUTOMATION_PAGE_LOAD_TIMEOUT` / `_EXPLICIT_WAIT_TIMEOUT` | `30` / `10` s | Selenium timeouts |
| `AUTOMATION_CHROME_BINARY` / `_CHROMEDRIVER_PATH` | unset | Explicit binaries (Docker); unset uses Selenium Manager |
| `AUTOMATION_CHROME_NO_SANDBOX` | `false` | Adds `--no-sandbox --disable-dev-shm-usage` for containers |
| `AUTOMATION_LOG_LEVEL` | `INFO` | Log level |
| `AUTOMATION_ARTIFACTS_DIR` | `<repo>/artifacts` | Where reports, logs and screenshots go |
| `AUTOMATION_PIPELINE_RUN_ID` | unset | Used as the log execution id; a random id is generated otherwise |

## Running the application

```bash
python -m briefcam_automation.main --env test --seed 42      # reproducible selection
python -m briefcam_automation.main --min-characters 30       # override the threshold
```

Picks an episode with at least 30 characters, two distinct characters from it (one multi-id
request), prints their introductions and the location comparison, and writes
`artifacts/characters_introduction.txt`. Exit codes: `0` success, `1` runtime failure (API,
validation, no eligible episode, filesystem), `2` invalid configuration.

## Running tests

```bash
pytest                       # everything (default env: dev)
pytest --env test            # headless
pytest -m unit               # unit tests only (no network, no browser)
pytest -m ui --headed        # UI tests with a visible browser
pytest tests/unit/test_config.py::test_defaults_match_the_assignment
```

Every run writes to `artifacts/`: `reports/junit.xml`, `reports/report.html`,
`reports/coverage/{html,coverage.xml}`, `logs/execution_<UTC>.log`, `screenshots/` (on UI failures).
`artifacts/` is git-ignored. The copy in the submission is **one real run, generated on 2026-12-15**
(macOS arm64, native, not the Docker or CI run) and force-added (`git add -f`; the coverage reports under `artifacts/reports/coverage` are not included):
`python -m pytest` (281 passed, 0 failed, 98% coverage; JUnit and HTML reports, execution
logs, one UI element screenshot) followed by `python -m briefcam_automation.main --env test --seed 42`
(`characters_introduction.txt`). The files are generator output with two changes: the coverage data
file and the coverage HTML's own `.gitignore` were removed so the report can be added, and local
paths were replaced by plain-text placeholders in `report.html`, `coverage.xml` and the two logs
(`PROJECT_ROOT` for the repository, `PYTHON_ROOT` for the Python installation, `HOME` for the home
directory, `pytest-of-USER` for pytest's temporary directory). Nothing else was edited, and the
JUnit report, the screenshot and the introductions file are byte-for-byte what the run produced.

Lint and format: `ruff check .` and `ruff format --check .`.

### Shortcuts (`make`)

A `Makefile` wraps the commands above, like npm scripts. Activate the venv first; `make help` lists
everything. It also exports `PYTHONPATH=src`, which sidesteps the macOS hidden-`.pth` problem
(see Known limitations).

| Local | Docker (run `make docker-build` first) |
|---|---|
| `make ui` / `make ui-headed` | `make docker-ui` |
| `make api` | `make docker-api` |
| `make unit` | `make docker-unit` |
| `make cli` / `make cli-execute` | `make docker-cli` / `make docker-cli-execute` |

Also `make all` (every test, headless), `make lint`, `make app` (Task 1 with `--seed 42`) and
`make site` (build and open the Pages site). `make unit` and `make cli` were run; the other
targets use the same commands as the sections above but were not each run through `make`.
A step-by-step Hebrew guide with and without Docker is in `docs/how-to-run.he.md`
(`docs/how-to-run.he.html` is the same guide rendered as a page).

## Docker

The image bundles Python 3.12, a **pinned Chrome for Testing** and its matching chromedriver
(selected by one `CHROME_VERSION` build argument and downloaded at build time), so nothing is
downloaded when the container runs. Chrome runs headless as non-root user `automation` (UID 1000).

```bash
# Build. Chrome for Testing is linux x86_64 only, hence --platform (needed on Apple Silicon).
docker build --platform linux/amd64 \
  --build-arg VCS_REF="$(git rev-parse HEAD)" \
  -t briefcam-automation:local .

# Run the whole suite; artifacts appear in ./artifacts owned by you.
mkdir -p artifacts
docker run --rm --platform linux/amd64 --user "$(id -u):$(id -g)" \
  -v "$PWD/artifacts:/app/artifacts" briefcam-automation:local

# Pass pytest arguments (the entrypoint is `python -m pytest`):
docker run --rm ... briefcam-automation:local -m unit
# Run the application instead of the tests:
docker run --rm ... --entrypoint python briefcam-automation:local -m briefcam_automation.main --seed 42
```

- **Configuration:** every setting is an `AUTOMATION_*` environment variable, e.g.
  `-e AUTOMATION_RANDOM_SEED=7 -e AUTOMATION_LOG_LEVEL=DEBUG` or `--env-file`. The image presets
  `AUTOMATION_ENV=test`, headless mode, the Chrome and chromedriver paths and `--no-sandbox`.
- **Artifacts:** reports, logs, screenshots and `characters_introduction.txt` go to
  `/app/artifacts`; mount a host directory there. When using `--user <host uid>` you **must**
  mount it (the image's own directory belongs to UID 1000 and is not writable by other users).
- **Exit code:** the entrypoint is `python -m pytest` in exec form, so the container exits with
  pytest's code (0 pass, 1 test failures, 5 nothing collected).
- **Browser limitations:** Chrome needs `--no-sandbox` without extra privileges and
  `--disable-dev-shm-usage` because Docker's default `/dev/shm` is 64 MB; both are applied through
  `AUTOMATION_CHROME_NO_SANDBOX`. On Apple Silicon the amd64 Chrome runs under emulation and is
  noticeably slower (about 20 s for the suite versus 8 s natively). The image is about 300 MB.
- **Traceability:** `VCS_REF` and the Chrome version are stored as image labels.

## CI/CD (GitHub Actions)

`.github/workflows/automation.yml` runs on `push` to `main`, on every `pull_request` and manually
(`workflow_dispatch`). The token is read-only (`contents: read`).

| Stage | What happens |
|---|---|
| 1. Code validation | Checkout, Python 3.12, install `requirements-dev.txt`, `ruff check`, `ruff format --check` |
| 2. Docker build | Image tagged `briefcam-automation:<commit SHA>` and `:run-<run id>-<attempt>`; the SHA is also stored as an OCI label |
| 3. Tests | The suite runs in the container with the host-user mount; the **pytest exit code is captured, not swallowed**, and handed to the gate |
| 4. Quality gate | `tools/quality_gate.py` evaluates the JUnit report and the exit code; a failing gate fails the workflow; the verdict goes to the job summary |
| 5. Publish | `artifacts/` (JUnit, HTML, coverage, logs, screenshots, introductions) is uploaded with `if: !cancelled()`, so it is published when tests fail |
| 6. Cleanup | `if: always()`: removes only this run's containers and image tags (named with the run id and attempt) |

Manual runs accept `pytest_args` (e.g. `-m unit`), `min_pass_rate` and `max_failures`. Inputs reach
the shell through environment variables, never by interpolation into scripts. A second step runs
`main` to produce `characters_introduction.txt`; it is published but is not part of the gate.

### Quality gate

```bash
python tools/quality_gate.py --junit artifacts/reports/junit.xml --pytest-exit-code "$CODE"
# thresholds: --min-pass-rate / MIN_PASS_RATE (default 100), --max-failures / MAX_FAILURES (default 0)
```

| Exit | Meaning |
|---|---|
| 0 | Gate passed |
| 1 | Tests ran, thresholds not met |
| 2 | **Infrastructure or report problem**: report missing or invalid, no tests executed, test errors, pytest exit code other than 0/1, report and exit code disagree, or an internal gate error |
| 3 | Invalid gate configuration (e.g. `MIN_PASS_RATE=150`) |

Pass rate = passed / executed, where skipped tests are excluded. Infrastructure problems fail
whatever the thresholds, so a relaxed threshold cannot turn an infrastructure failure green
(verified: pytest exit 5 with `min 0, max 99` still returns 2).

### GitHub Pages: tabbed artifact site

`.github/workflows/pages.yml` publishes one run's artifacts as a static site. It is separate from
`automation.yml` (different triggers, and its concurrency group cannot cancel the pipeline's runs).

| Aspect | Behaviour |
|---|---|
| Triggers | `push` to `main` (a merge), `pull_request_review` **submitted and approved** on a PR whose base is `main` (any other review state skips the job), and manual `workflow_dispatch` |
| Tests | The job builds the image and runs the suite itself, so it does not depend on `automation.yml`. This means the suite runs twice on a push to `main` |
| Deploys when tests fail | Yes. The test step never fails the job, the site step runs with `!cancelled()`, and the `deploy` job runs unless the build job was skipped or cancelled. A run with no results still deploys a site that says "NO RESULTS" |
| Run status | The quality gate is the last step of the build job, after the Pages artifact is uploaded, so a red test run makes the workflow red **without blocking the deploy** |
| Permissions | Build job `contents: read`; only the deploy job has `pages: write` and `id-token: write`. Deploys are serialized (`cancel-in-progress: false`) |

`python -m tools.pages.build_site --artifacts artifacts --output site` builds the site locally. One
`index.html` with accessible, keyboard-navigable tabs (deep links such as `#logs` work), laid out like
the artifacts directory:

| Tab | Source | Shows |
|---|---|---|
| Overview | `reports/junit.xml`, `coverage.xml`, workflow variables | Verdict (never green without results or with a non-zero pytest exit code), totals, pass rate, coverage, failed test names, commit, run link |
| Reports | `reports/` | `junit.xml` and the pytest-html report embedded |
| Coverage | `reports/coverage/` | The coverage HTML embedded, `coverage.xml` linked |
| Logs | `logs/*.log` | Each log inline, newest first, errors and warnings highlighted (files over 1 MB are linked only) |
| Screenshots | `screenshots/*.png` | A gallery |
| Introductions | `characters_introduction.txt` | The generated text |

All artifacts are also copied into the site (`artifacts/...`) so the raw files can be opened. A
group with nothing produced still gets its tab, marked with a zero count. Log and text content is
HTML-escaped, symlinks are never copied, and the page makes no external requests.

**One-time setup (not done):** repository Settings, Pages, Source: **GitHub Actions**.

**Caveats:**
- **The workflow has never run on GitHub.** The site builder was run locally against a real run's
  artifacts and checked in headless Chrome (tabs, keyboard, deep link, both embedded reports).
- **The approved-PR trigger may be rejected.** Deployments to the `github-pages` environment are
  subject to its branch protection rules, which by default allow only the default branch. A PR
  approval runs on `refs/pull/<n>/merge`, so that deploy can fail until the environment rules are
  changed (Settings, Environments, github-pages). Not tested. Also note that when it does deploy,
  an approved but unmerged PR replaces the live site, and the last deploy wins.
- **Fork PRs** get a read-only token, so their approval-triggered deploy cannot work.
- **The site is public** if the repository is. Logs have secrets redacted by the framework, but
  they and the reports contain runner paths and test output.

### Email notification after a merge

The **Notification job** (`notify` in `pages.yml`) emails the result once a change reaches `main`, with a link to the
deployed report (`https://milestone.dvir-levy.dev` unless the variable `SITE_URL` says otherwise).

| Aspect | Behaviour |
|---|---|
| When | `push` to `main` only. A merged PR is a push to `main` too, so both are covered. PR approvals and manual runs do not send mail |
| After the deploy | The job needs a **successful deploy**, so the link never points at an older report. If the deploy itself failed there is no email, only the red workflow |
| Two emails | **Success** (green banner, subject `✅ Tests passed · BriefCam Automation · main@<sha>`) and **failure** (red banner, subject `❌ Tests failed ...`, or `⚠️ No test results ...` when the JUnit report is missing or the pytest exit code disagrees). Anything not clearly green is a failure email |
| Content | The Overview only: verdict, totals, pass rate, coverage, up to 10 failed test names, commit, branch, trigger, run link, and a button to the full report. Styled like the report site (same palette and header, author credit). Inline CSS and tables, no images, no scripts, everything HTML-escaped |
| Rendering | `python -m tools.notify.build_email` renders the email in the build job and hands it to `notify` through job outputs. It only renders, so nothing is sent from a local run |
| Sending | `dawidd6/action-send-mail` v24 (the latest release at the time of writing), pinned to the commit of its tag because it receives the SMTP password. `require_tls: true` so the password is never sent over an unencrypted connection |

**Configure in the repository (Settings, Secrets and variables, Actions), none of it done:**

| Name | Kind | Purpose |
|---|---|---|
| `MAIL_USERNAME` | secret | SMTP user, also used as the sender address |
| `MAIL_PASSWORD` | secret | SMTP password (for Gmail an app password, not the account password) |
| `NOTIFY_RECIPIENTS` | variable | Comma-separated recipients |
| `SMTP_SERVER`, `SMTP_PORT` | variables, optional | Default `smtp.gmail.com` and `465`, which is an assumption about the mail provider |
| `SITE_URL` | variable, optional | Defaults to `https://milestone.dvir-levy.dev` |

If a required secret or variable is missing, the job logs a warning and sends nothing instead of failing.
The custom domain itself is set in Settings, Pages (a workflow cannot set it).

**Caveats:** never run on GitHub. The renderer and the job outputs hand-off are tested; the actual
send is not. The action's inputs were checked against its v24 `action.yml`, which is all that was done with it. The mail
provider may reject the login or mark the message as spam. The suite runs twice on a push to
`main` (here and in `automation.yml`).

### Cleanup and its limits

Cleanup runs on success, failure and cancellation (`if: always()`), and only touches names derived
from this run's id and attempt, so it cannot remove another run's resources. It is best effort: if
the runner is killed outright (power loss, forced termination, timeout of the whole job) no step
runs. GitHub-hosted runners are discarded after each job, so nothing leaks there; on a
self-hosted runner leftovers would need a separate periodic prune.

## Azure infrastructure (Terraform)

> **Validated statically only.** Nothing here has been planned, applied or deployed; no Azure
> account or credentials were used and no cloud resource exists.

`terraform/` defines one temporary environment: a **resource group** and an **Azure Container
Instances** container group that runs the automation image once (`restart_policy = "Never"`,
no public IP) and stops.

**Why ACI.** The workload is a short-lived, single-container batch job. ACI starts a container
in seconds with no cluster, VM or control plane to operate, bills per second only while it runs,
and each group is isolated. AKS, VMs or App Service would add standing infrastructure that
needs patching and costs money while idle.

### Variables

| Variable | Default | Purpose |
|---|---|---|
| `environment_name` | required | Short env name (`nightly`, `pr-42`); 1-12 chars `[a-z0-9-]` |
| `pipeline_run_id` | required | CI run id; part of names and the `pipeline_run_id` tag |
| `owner` | required | `owner` tag |
| `container_image` | required | Image reference (prefer an immutable tag or digest) |
| `location` | `westeurope` | Azure region |
| `cpu` / `memory_gb` | `1` / `4` | Container resources (memory at least 2 for headless Chrome) |
| `ttl_hours` | `24` | Whole hours; written to the `ttl` tag |
| `name_prefix` | `briefcam-auto` | Fixed name prefix (the cleanup CLI scopes on it) |
| `purpose` | `briefcam-automation` | `purpose` tag (the cleanup CLI scopes on it) |
| `environment_variables` | `{}` | Non-secret `AUTOMATION_*` settings |
| `registry_server` / `registry_identity_id` | `null` | Private registry and the managed identity that pulls from it (set together) |

### Metadata contract (shared with the cleanup CLI)

| Field | Format | Notes |
|---|---|---|
| `owner` | string | Required |
| `purpose` | string | `briefcam-automation`; cleanup only touches this purpose |
| `creation_time` | `YYYY-MM-DDTHH:MM:SSZ` | UTC, second precision, set once by `time_static` |
| `ttl` | integer string, **hours** | Azure tag values are strings; `"24"` |
| `pipeline_run_id` | string | Required |

`expiration_time = creation_time + ttl hours`; the `expires_at` output computes it the same way
the cleanup CLI will. **`creation_time` stays stable** because it comes from `time_static`, which
is evaluated once at creation, whereas `timestamp()` would change on every run. (That the value
stays unchanged across a second apply is a property of the provider and is *not* demonstrated
here: no apply was run.)

### Design notes

- **Independent environments.** Every environment is its own resource group with its own state
  (use a distinct state key per environment, e.g. `<environment_name>-<run id>.tfstate`), so
  parallel environments share nothing.
- **Naming and collisions.** Names are `<prefix>-<environment>-<run id>-<4-char random suffix>`,
  at most 57 characters (limit 63). The run id separates pipelines; the random suffix separates a
  re-run of the same run id. Input validation enforces the length and character rules.
- **How Azure gets the image.** A public registry needs nothing. For a private registry (ACR),
  set `registry_server` and `registry_identity_id`: a user-assigned managed identity with the
  `AcrPull` role pulls the image, so **no registry password exists** anywhere. *Not implemented:*
  the workflow does not push the image to any registry yet.
- **Credentials.** Nothing sensitive is in the Terraform files. Terraform authenticates to Azure
  from the environment (`ARM_SUBSCRIPTION_ID`; in CI a GitHub OIDC federated credential, so no
  stored client secret). Application secrets, if ever needed, would come from Key Vault as secure
  environment variables; `environment_variables` deliberately accepts non-secret values only.
- **Preserving artifacts in a real deployment** *(proposal, not implemented)*. A container
  group's filesystem is lost when it is deleted. Mount an Azure Files share at `/app/artifacts`
  (storage key read from Key Vault), or upload to Blob Storage with the managed identity at the
  end of the run; `az container logs` covers the console log in the meantime.
- **Remote state** *(proposal, not configured)*. Use the `azurerm` backend on a storage account
  with blob versioning and soft delete, and Entra authentication instead of account keys:
  `terraform init -backend-config="storage_account_name=..." -backend-config="container_name=..."
  -backend-config="key=<environment>.tfstate" -backend-config="use_azuread_auth=true"`.
  **Locking** uses an Azure blob lease taken automatically during plan/apply, so two runs cannot
  write the same state at once. **Access control** is RBAC: the pipeline identity gets
  `Storage Blob Data Contributor` on that container only; people get read access at most.
  State can contain sensitive values, so the account is private with no public blob access.
- **Removal after execution.** The environment is one resource group: `terraform destroy` (run
  from an `if: always()` pipeline step) or `az group delete` removes everything at once.
- **Expired environments.** If the pipeline died before destroying, the `ttl` and
  `creation_time` tags let the cleanup CLI (Task 7) find environments past their expiry; it runs
  as a dry run by default and only touches resources with this project's purpose and name prefix.

### Validation (the only thing that was run)

```bash
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD/terraform:/workspace" -w /workspace \
  hashicorp/terraform:1.17.3 fmt -check -diff
docker run ... hashicorp/terraform:1.17.3 init -backend=false -input=false
docker run ... hashicorp/terraform:1.17.3 validate
```

Terraform is not installed locally, so the pinned image is used; the CI `terraform` job runs the
same three commands. Variable validation rules were also exercised with `terraform console`
(read-only). Providers are pinned (`azurerm ~> 5.16`, `time ~> 0.14`, `random ~> 3.9`) and
`.terraform.lock.hcl` is committed with hashes for linux and macOS on amd64 and arm64.

**Not validated:** `terraform plan` and `apply` against a real subscription; whether ACI accepts
the chosen region, quota or sizes; Chrome's behaviour inside ACI; the private-registry identity
path; the state backend; and the observed tag values after a real creation. `validate` proves the
configuration is syntactically and schema-correct, not that the deployment works.

## Cleanup CLI (simulated)

Finds expired Azure test environments in a local JSON file (an array of resource objects) and
reports them. **Dry run by default; `--execute` only *simulates* deletion. No Azure SDK or API is
used, so nothing can be deleted.**

```bash
python -m tools.cleanup.cli --input examples/azure_resources.json              # dry run
python -m tools.cleanup.cli --input examples/azure_resources.json --execute    # simulated deletion
# reproducible evaluation instant, and scope options:
python -m tools.cleanup.cli --input examples/azure_resources.json --now 2026-12-15T12:00:00Z \
  --purpose briefcam-automation --name-prefix briefcam-auto
```

**Input record** (same contract as `terraform/`): `id`, `name`, and `tags` with `owner`, `purpose`,
`creation_time` (ISO-8601 with `Z` or an offset; naive timestamps are rejected), `ttl` (whole
**hours**, 1 to 8760) and `pipeline_run_id`. An optional `"locked": true` makes the *simulated*
deletion fail, mimicking an Azure resource lock (this is how the partial-failure path is exercised).

**Expiration:** `expiration_time = creation_time + ttl hours`, evaluated in UTC; a resource is
expired when `expiration_time <= now`. The calculation is a pure function (`expiration.py`) and
`now` is injectable (`--now`).

**Safety rules**, applied in this order:

1. Records that are not objects, or lack `id`, `name` or `tags`, are **skipped**.
2. A resource is **in scope** only if `tags.purpose` equals `--purpose` *and* its name **starts
   with** `--name-prefix` (defaults match the Terraform defaults; a test enforces this). Anything
   else is reported as **out of scope** and is never validated or touched, even if it is expired.
3. In-scope resources with missing tags, an invalid `creation_time` or `ttl`, or a non-boolean
   `locked` are **skipped** with the reason in the report.
4. Only valid, in-scope, expired resources become **cleanup candidates**. Skipping is safe and
   does not fail the run.

The report lists totals (inspected, out of scope, skipped, active, expired, candidates), every
skipped resource with its reason, the candidates (oldest expiry first) and, with `--execute`,
the per-resource simulated result. Logs go to stderr and the execution log; the report to stdout.

| Exit code | Meaning |
|---|---|
| 0 | Success, including nothing to clean and runs that only skipped invalid records |
| 1 | Partial failure: at least one simulated deletion failed |
| 2 | Invalid input: missing or unreadable file, invalid JSON, not an array, bad arguments |
| 3 | Unexpected operational failure |

## Logging

One configuration (`logging_config.py`): UTC timestamps, level, execution id, component name,
message; console and file handlers; secrets redacted from every record; no duplicate handlers.

## Incomplete tasks and unverified items

All eight assignment tasks have an implementation. These items are **not** done or not verified:

| Item | State |
|---|---|
| GitHub Actions workflow execution | Never run on GitHub. Only linted and replayed locally |
| Native linux/amd64 Docker run | Only run under emulation on Apple Silicon |
| `terraform plan` / `apply`, real Azure resources | Not done, by design. Only `fmt -check`, `init -backend=false`, `validate` |
| ACI sizing, private-registry path, state backend, tag values after creation | Untested design, documented as such |
| Real Azure deletion | Not implemented, by design. Deletion is simulated |
| Container registry push and artifact persistence in Azure | Proposed only, not in the workflow or Terraform |
| Cleanup CLI exit code 3 | Only reachable through a mocked unexpected failure |
| GitHub Pages workflow (`pages.yml`): enabling Pages, a real deploy, the approved-PR trigger against the `github-pages` environment rules | Not done or tested. Only the site builder was run, locally |
| Result email (Notification job): no email was ever sent; the SMTP login, the third-party action, delivery and the report link in a real inbox are untested. Only the renderer was run locally | Not done or tested |
| Monitoring, metrics and alerts from `docs/troubleshooting.md` | Proposals only. Nothing collects or evaluates them |

## Future improvements

- Run the workflow on GitHub and pin actions by commit SHA.
- Push the image to a registry and run it in ACI from a workflow, with a remote Terraform state
  backend (storage account with locking) and a managed identity, still behind explicit approval.
- Persist run artifacts from ACI to Azure Files or Blob storage.
- Replace the simulated deletion with an Azure SDK deleter behind the same interface, keeping the
  dry-run default, the scope checks and an explicit confirmation.
- Store test results across runs and compute the reliability metrics and the two alerts.
- Build a multi-architecture image so Apple Silicon can run natively.
- Keep the virtual environment outside synced folders to avoid the macOS hidden-flag problem.

## Technical decisions and trade-offs

- **pytest-html instead of Allure**: one self-contained file, no Java or extra CLI in Docker/CI.
- **Editable install** instead of `sys.path` changes; `PROJECT_ROOT` assumes an editable install
  (the Docker image must use one or set paths through environment variables).
- **`HttpClient` returns any HTTP status** and raises only for network failures; API clients decide
  what is an error, which keeps transport and API semantics separate.
- Retries live in the transport (urllib3 `Retry`), idempotent methods only.

## Known limitations and troubleshooting

- Local UI validation ran natively on macOS arm64 (Chrome 158). The Docker image was validated on
  the same machine as linux/amd64 under emulation; execution on a native amd64 host and in CI has
  not been done yet.
- **The workflow has not run on GitHub.** It is linted (actionlint 1.7.7) and its steps were
  replayed locally; behaviours that only exist on GitHub (action versions, `upload-artifact`,
  concurrency cancellation, the job summary rendering) are unverified. Actions are pinned by major
  version tag, not by commit SHA.
- The live API tests and the UI test depend on rickandmortyapi.com: an outage fails them by design.
- **macOS: `ModuleNotFoundError: briefcam_automation` after install.** Python 3.12 ignores `.pth`
  files carrying the macOS `hidden` flag. This happened several times in this repository (cause not
  identified; the project lives under `~/Desktop`, possibly managed by iCloud). Check with `ls -lO .venv/lib/python3.12/site-packages/*.pth`; fix with
  `chflags -R nohidden .venv`.
