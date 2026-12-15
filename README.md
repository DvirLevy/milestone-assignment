# briefcam-automation

Automation solution for the BriefCam RMS home assignment: a Python framework (API client, Selenium
UI, configuration, logging, reporting) and, on top of it, the assignment tasks.

> **Status: Tasks 1-4 implemented; Tasks 5-8 (CI, Terraform, cleanup CLI, troubleshooting) are not
> started.** Tasks are built one at a time. This README documents only what exists. See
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
| Tasks 5-8: GitHub Actions + quality gate, Terraform, cleanup CLI, troubleshooting | Not started |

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
Dockerfile  .dockerignore
pyproject.toml  requirements.txt  requirements-dev.txt  .python-version
```

Packages for later tasks (`tools/`, `terraform/`, workflows) are created when their task is
implemented.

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
`artifacts/` is git-ignored; a curated sample run is added for the submission at the end.

Lint and format: `ruff check .` and `ruff format --check .`.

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

## Logging

One configuration (`logging_config.py`): UTC timestamps, level, execution id, component name,
message; console and file handlers; secrets redacted from every record; no duplicate handlers.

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
- The live API tests and the UI test depend on rickandmortyapi.com: an outage fails them by design.
- **macOS: `ModuleNotFoundError: briefcam_automation` after install.** Python 3.12 ignores `.pth`
  files carrying the macOS `hidden` flag. This happened several times in this repository (cause not
  identified; the project lives under `~/Desktop`, possibly managed by iCloud). Check with `ls -lO .venv/lib/python3.12/site-packages/*.pth`; fix with
  `chflags -R nohidden .venv`.
