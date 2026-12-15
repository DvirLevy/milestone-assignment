# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

`briefcam-automation`: a BriefCam RMS home-assignment solution (Python 3.12 only). A Rick and Morty API client plus a Selenium UI test, wrapped in Docker, a GitHub Actions pipeline with a quality gate, Terraform for Azure Container Instances, and a *simulated* Azure cleanup CLI. The README's "Implementation status" table is deliberately honest about what has been run: Terraform is only statically validated, the workflow has not run on GitHub, and the cleanup CLI never calls Azure. Keep docs consistent with that; don't claim more than was verified (`docs/traceability.md` maps requirements to evidence).

## Commands

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt && pip install -e . --no-deps   # editable install of src/

pytest                         # everything (default env: dev = visible browser)
pytest --env test              # headless
pytest -m unit                 # no network, no browser
pytest -m api                  # live rickandmortyapi.com
pytest -m ui --headed          # Selenium, visible Chrome
pytest tests/unit/test_config.py::test_defaults_match_the_assignment   # single test

ruff check . && ruff format --check .

python -m briefcam_automation.main --env test --seed 42     # the Task 1 app
python -m tools.cleanup.cli --input examples/azure_resources.json [--execute]
python tools/quality_gate.py --junit artifacts/reports/junit.xml --pytest-exit-code "$CODE"
```

Every pytest run (via `addopts` in `pyproject.toml`) writes JUnit, HTML and coverage into `artifacts/` and uses `--strict-markers`, `--import-mode=importlib`. `artifacts/` is git-ignored, but a real run's copy was force-added (`git add -f`) for the submission.

Docker (needs `--platform linux/amd64`; Chrome for Testing is x86_64 only) and Terraform validation commands are in the README. Terraform is not installed locally; use the pinned `hashicorp/terraform` image.

## Architecture

Layered under `src/briefcam_automation/`; `main.py` and the tests compose the layers:

- `config.py`: a single immutable, validated pydantic-settings `Settings`. Loads `.env.<env>`, then `.env.<env>.local`, then real env vars (`AUTOMATION_*`). Env chosen by `--env` or `AUTOMATION_ENV`. Invalid config fails at startup (exit code 2).
- `api/http_client.py` is a generic transport (session, timeouts, bounded retries) that knows nothing about the Rick and Morty API. `api/rick_and_morty_client.py` sits on top (endpoints, pagination). `validators/response.py` converts status/JSON into domain errors (`exceptions.py`) and Pydantic `models/`.
- `services/`: pure business logic (episode selection with an injected `random.Random`, location comparison returning `SAME`/`DIFFERENT`/`UNDETERMINED` on `location.url`, introductions text). `character_service.py` orchestrates them.
- `ui/browser_factory.py` creates Chrome per test (always quit in fixture teardown); `ui/pages/character_image_page.py` is the page object.
- `utils/sanitize.py` redacts secrets from logs; `utils/screenshots.py` handles failure screenshots.

Outside the package:

- `tools/quality_gate.py` (standard library only) reads the JUnit XML plus pytest's exit code. Infrastructure problems (missing report, exit code 5, mismatch) return 2 regardless of thresholds; threshold failure returns 1.
- `tools/cleanup/`: `expiration.py` (`creation_time + ttl hours`, UTC), `resources.py` (classify against purpose/name-prefix scope), `deletion.py` (`SimulatedDeleter`), `cli.py` (dry run by default). Imports from `briefcam_automation`, which is why pytest's `pythonpath = ["."]` is set.
- `terraform/` and the cleanup CLI share one **metadata contract** (tags `owner`, `purpose`, `creation_time`, `ttl` in hours as a string, `pipeline_run_id`) and the name prefix `briefcam-auto`. Change both sides together; `tests/unit/test_metadata_contract.py` guards it.
- `.github/workflows/automation.yml`: validate, Docker build, run tests in container (exit code captured, not swallowed), quality gate, upload artifacts (`!cancelled()`), cleanup (`always()`). Workflow inputs reach shell via env vars, never interpolation.

## Conventions

- Ruff with a strict rule set including `ANN` (type annotations required); line length 100.
- Test markers `unit`, `api`, `ui` (set from the directory) plus a category on api/ui tests: `sanity`, `functional`, `negative`. Api/ui tests describe themselves with `step()` / `verify()` from `utils/steps.py`; `tests/conftest.py` renders them in the HTML report. Unit tests mock HTTP with `responses`.
- Committed `.env.dev` / `.env.test` are non-secret; secrets go in git-ignored `.env.<env>.local`.
