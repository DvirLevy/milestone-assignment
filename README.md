# briefcam-automation

Automation solution for the BriefCam RMS home assignment: a Python framework (API client, Selenium
UI, configuration, logging, reporting) and, on top of it, the assignment tasks.

> **Status: framework foundation only.** Assignment tasks 1-8 (Rick and Morty logic, tests, Docker,
> CI, Terraform, cleanup CLI, troubleshooting) are **not implemented yet** and are built one task at
> a time. This README documents only what exists. See [Implementation status](#implementation-status).

## Implementation status

| Area | Status |
|---|---|
| Config, logging, errors, HTTP client, response validation, browser factory, screenshots | Implemented and unit-tested |
| Headless Chrome start/stop through Selenium Manager | Validated locally (macOS, Chrome 158) |
| Task 1: Rick and Morty client, models, selection, introductions | Not started |
| Task 2: API integration tests | Not started |
| Task 3: Selenium image test and page object | Not started |
| Tasks 4-8: Docker, GitHub Actions, Terraform, cleanup CLI, troubleshooting | Not started |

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
   validators/response.py    utils/screenshots.py
   (status + Pydantic)       (safe names, UTC)
```

- **HTTP transport** (`HttpClient`) knows nothing about the Rick and Morty API: it handles the
  pooled session, timeouts and bounded retries. API-specific clients (Task 1) sit above it.
- **Validation** (`validators/response.py`) turns status codes and JSON into domain errors
  (`NotFoundError`, `ResponseValidationError`) and validated Pydantic models.
- **Browser** instances are created per test by `BrowserFactory` and always quit in fixture teardown.
- **Config** is one validated, immutable `Settings` object; invalid values fail at startup.

## Project structure

```text
src/briefcam_automation/
├── api/http_client.py        # requests.Session, timeouts, bounded retries
├── ui/browser_factory.py     # Chrome options, headless, local or explicit driver path
├── validators/response.py    # ensure_status, parse_response
├── utils/                    # sanitize.py (secret redaction), screenshots.py
├── config.py  exceptions.py  logging_config.py
tests/{unit,api,ui}/ + conftest.py
.env.dev  .env.test           # committed, non-secret
pyproject.toml  requirements.txt  requirements-dev.txt  .python-version
```

Packages for later tasks (`models/`, `services/`, `ui/pages/`, `tools/`, `terraform/`) are created
when their task is implemented.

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

- Local UI validation ran on macOS arm64 only. Docker/CI execution is not yet implemented or validated.
- **macOS: `ModuleNotFoundError: briefcam_automation` after install.** Python 3.12 ignores `.pth`
  files carrying the macOS `hidden` flag. This happened once in this repository (cause not
  identified). Check with `ls -lO .venv/lib/python3.12/site-packages/*.pth`; fix with
  `chflags -R nohidden .venv`.
