# Requirement-to-implementation traceability

Maps every requirement of the assignment to the code that implements it and to the evidence that it works.

**Status legend**

| Mark | Meaning |
|---|---|
| **Verified** | Executed, with the result stated. "Fresh" means re-run on 2026-12-15 while writing this file |
| **Verified earlier** | Executed earlier in the development of this repository, not re-run for this file. The final verification re-runs these |
| **Linted only** | Static checks passed, but the thing was never executed in its real environment |
| **Simulated** | Behaviour is real but the effect is deliberately not (no Azure call is made) |
| **Not done** | Not implemented or not run, and said so |

**Fresh results (2026-12-15, native macOS arm64, Python 3.12, Chrome 158):** `ruff check` clean, `ruff format --check` clean (59 files),
281 tests collected and passed in 8.9 s with 98% coverage (unit 271, API 4, UI 6). Cleanup CLI on `examples/azure_resources.json`:
dry run exit 0, `--execute` exit 1 (one simulated deletion refused because the resource is locked).

**Final verification (2026-12-15, after the rows below were written).** These re-runs upgrade the matching "verified earlier" rows to fresh results:

| Check | Result |
|---|---|
| Docker image rebuilt (linux/amd64, emulated on Apple Silicon) | Build exit 0, about 308 MB, non-root user, revision label set |
| Full suite in the container, host user, mounted artifacts directory | 281 passed in 18.6 s, exit 0, host files owned by the host user |
| `main --seed 42` in the container | Exit 0, `characters_introduction.txt` written to the mount, result `DIFFERENT` |
| Cleanup dry run in the container | Exit 0, 10 inspected, 3 candidates |
| Quality gate on the container's JUnit report | PASS, exit 0 (281 collected, 281 passed, 100%) |
| `terraform fmt -check`, `init -backend=false`, `validate` (pinned 1.17.3 image, on a scratch copy) | All exit 0, lock file unchanged |
| `actionlint` 1.7.7 on the workflow | Exit 0, no findings |
| Secrets scan (key, token and password patterns, state, tfvars and key files) | No secrets. Only the redaction code and its test data matched. `.env.dev` and `.env.test` contain non-secret values only |

Still not done: running the workflow on GitHub, a native amd64 Docker run, `terraform plan` or `apply`, cleanup exit code 3 outside a mock,
and rendering the Mermaid diagram. The failing-gate and cancellation paths were verified by the earlier local replay, not re-run here.

---

## Task 1: API interaction and data modelling

| # | Requirement | Implementation | Evidence |
|---|---|---|---|
| 1.1 | Retrieve all episodes, including pagination | `api/rick_and_morty_client.py: get_all_episodes` follows `info.next`, with a visited-page guard | Unit tests on pagination (mocked). Live API test of pagination. Verified (fresh) |
| 1.2 | Filter episodes with at least 30 characters | `services/selection.py` (pure function) | Unit tests, including boundary values. Verified (fresh) |
| 1.3 | Randomly select one eligible episode | `services/selection.py`, injected `random.Random` | Unit tests with a seeded generator. Verified (fresh) |
| 1.4 | Two distinct characters from that episode | `services/selection.py` (samples without replacement) | Unit tests for distinctness. Verified (fresh) |
| 1.5 | Retrieve both characters | `get_characters`: one multi-id request, normalises a single object, validates returned ids | Unit tests (mocked). Live run `main --env test --seed 42`, exit 0. Verified earlier |
| 1.6 | Validated Python objects | `models/character.py`, `models/episode.py` (Pydantic v2) | `test_models.py`. Verified (fresh) |
| 1.7 | Human-readable introductions | `services/introductions.py: introduce` (a/an handled) | `test_introductions.py`. Verified (fresh) |
| 1.8 | Save to `characters_introduction.txt` | `services/introductions.py: write_report`, called by `main.py` | Written by the live run and by the container run. Verified earlier |
| 1.9 | Compare locations | `services/location.py: compare_locations` by `location.url`; states `SAME`, `DIFFERENT`, `UNDETERMINED` | `test_location_comparison.py`. Verified (fresh) |
| 1.10 | Report whether both share a location | `describe_comparison`, printed and written to the file | Live run printed `DIFFERENT`. Verified earlier |
| 1.11 | `requests.Session`, configurable timeouts | `api/http_client.py` (one pooled session, connect and read timeouts from `Settings`) | `test_http_client` tests. Verified (fresh) |
| 1.12 | Bounded retries on transient failures only | urllib3 `Retry`, idempotent methods, statuses 429/500/502/503/504 and connection errors | Unit tests include retry and no-retry cases. Verified (fresh) |
| 1.13 | Handle HTTP errors and malformed responses | `validators/response.py`, `NotFoundError`, `ResponseValidationError` | Unit tests. Verified (fresh) |
| 1.14 | Close HTTP resources | Client is a context manager, session closed on exit | Unit test. Verified (fresh) |
| 1.15 | Logging of requests and failures | `logging_config.py`, module loggers, secrets redacted | Log files in `artifacts/logs`. Verified (fresh) |
| 1.16 | Minimum count configurable, default 30 | `--min-characters`, `Settings` | `--min-characters 9999` gave exit 1 earlier. Verified earlier |
| 1.17 | No eligible episode handled | `NoEligibleEpisodeError`, `main.py` exit 1 | Unit and CLI test. Verified (fresh) |
| 1.18 | Deterministic selection (seed or injected generator) | `--seed`, `Settings.random_seed`, injected RNG | Same seed gave identical output twice. Verified earlier |
| 1.19 | Two unknown locations are not "same" | `UNDETERMINED` state | Parametrised unit tests. Verified (fresh) |

## Task 2: Automated testing

| # | Requirement | Implementation | Evidence |
|---|---|---|---|
| 2.1 | Positive API test (known character, attributes, types) | `tests/api/test_rick_and_morty_api.py` (id 1 is Rick Sanchez) | API suite 4 passed against the live service. Verified (fresh) |
| 2.2 | Negative API test (nonexistent character) | Same file: id 999999 raises `NotFoundError` with status 404 | Verified (fresh) |
| 2.3 | Location tests: same and different | `tests/unit/test_location_comparison.py` | Verified (fresh) |
| 2.4 | Edge cases: unknown locations, invalid data, no eligible episode, distinct selection, pagination, transient failures | `test_location_comparison.py`, `test_models.py`, `test_selection.py`, `test_rick_and_morty_client.py` | Verified (fresh) |
| 2.5 | Fixtures, parametrisation, markers, mocked HTTP for unit, real API for integration | `tests/conftest.py`, `tests/unit/conftest.py`, markers `unit`/`api`/`ui` in `pyproject.toml`, `responses` | Marker runs: unit 271, API 4, UI 6. Verified (fresh) |
| 2.6 | No assertions on random identities, no shared state, no automatic retries | Seeded generators and invariant assertions. No retry plugin installed | Unit tests pass across seeds. Verified earlier |
| 2.7 | JUnit XML, HTML report, coverage | `pyproject.toml` pytest options. Written to `artifacts/reports/` | Files produced by the fresh run. Verified (fresh) |

## Task 3: Selenium UI automation

| # | Requirement | Implementation | Evidence |
|---|---|---|---|
| 3.1 | Open the image URL of a selected character | `tests/ui/test_character_image.py` (live, seeded) | UI suite 6 passed. Verified (fresh) |
| 3.2 | Verify displayed and actually loaded | `ui/pages/character_image_page.py: ImageState` (displayed, `complete`, `naturalWidth > 0`) | Offline `data:` page tests cover loaded and broken images. Verified (fresh) |
| 3.3 | Screenshot named `CHARACTER_NAME-ID-TIMESTAMP.png` | `utils/screenshots.py` (sanitised name, UTC timestamp) | Fresh files, for example `Mortys_Lawyer-512-20261215T134012Z.png`. Verified (fresh) |
| 3.4 | Release browser resources even on failure | Fixture with `yield` and `try/finally`, `driver.quit()` | Verified earlier (no leftover Chrome processes) |
| 3.5 | Browser Factory, Page Object, WebDriver fixture, central config | `ui/browser_factory.py`, `ui/pages/`, `tests/conftest.py`, `config.py` | Verified (fresh) |
| 3.6 | Explicit waits only, no `time.sleep`, no implicit waits | `WebDriverWait`, stale elements handled | Codebase search for `time.sleep` and implicit waits found none. Verified earlier |
| 3.7 | Headless, window size, wait and page-load timeouts, local and Docker | `Settings`, `AUTOMATION_CHROME_*` variables | Native run and container run. Verified earlier (container) |
| 3.8 | No unexpected driver download in Docker | Chrome for Testing and a matching chromedriver installed in the image | Offline Chrome tests passed with the network cut. Verified earlier |

## Task 4: Docker

| # | Requirement | Implementation | Evidence |
|---|---|---|---|
| 4.1 | Python, dependencies, Chrome and a compatible driver | `Dockerfile` (`python:3.12-slim-bookworm`, Chrome for Testing 158.0.8127.109 and driver, pinned requirements) | Image built (about 300 MB, linux/amd64). Verified earlier |
| 4.2 | Headless, environment-based configuration | `AUTOMATION_*` presets and overrides | Override test run in the container. Verified earlier |
| 4.3 | Reproducible, pinned | Pinned requirements, pinned Chrome version build argument | Verified earlier |
| 4.4 | Non-root user | uid 1000, `HOME=/home/runtime` | Default-user run, 114 unit tests passed. Verified earlier |
| 4.5 | Exit codes preserved | Exec-form `ENTRYPOINT ["python","-m","pytest"]` | Exit 0, 1 and 5 observed. Verified earlier |
| 4.6 | No credentials in the image | `.dockerignore` excludes `.env.*.local`, `*.tfvars`, `.git` | Review of the build context. Verified earlier |
| 4.7 | Artifacts outside the container, permissions work | Mounted `./artifacts`, run with `--user $(id -u):$(id -g)` | Host files owned by uid 501. Verified earlier |
| 4.8 | Documented build, run, variables, mounting, limits | README "Docker" section | Documentation. Verified (read) |
| 4.9 | Actual build and run | See above | Ran under emulation on Apple Silicon. **Not run on a native amd64 host** |

## Task 5: GitHub Actions and the quality gate

| # | Requirement | Implementation | Evidence |
|---|---|---|---|
| 5.1 | Stage 1: checkout, Python, install dev deps, Ruff lint and format check | Job `validate` | actionlint 1.7.7 found no issues. Steps replayed locally. **Not run on GitHub** |
| 5.2 | Stage 2: build image tagged with the SHA and the run id | Job `test`, build step | Replayed locally. **Not run on GitHub** |
| 5.3 | Stage 3: tests in the container, configurable parameters, exit codes preserved | Job `test`, run step, workflow inputs passed through `env:` | Replayed locally. **Not run on GitHub** |
| 5.4 | Stage 4: configurable gate (pass rate, max failures, no tests, missing reports, exit codes) | `tools/quality_gate.py`. Exit 0 pass, 1 thresholds, 2 infrastructure, 3 config | 47 unit tests. Local replays gave 0, 1, 2 and 3. Mutation checks were caught. Verified earlier and (fresh) for the unit tests |
| 5.5 | Default threshold 100%, configurable | `MIN_PASS_RATE`, `MAX_FAILURES` | Verified earlier |
| 5.6 | Infrastructure failures are not hidden by relaxed thresholds | Infrastructure problems always exit 2 | Tests and a local replay (relaxed gate with pytest exit 5 gave exit 2). Verified earlier |
| 5.7 | Stage 5: publish all artifacts even on failure | `upload-artifact` with `if: !cancelled()` | **Linted only** |
| 5.8 | Stage 6: cleanup on success and failure, scoped to this run, limits documented | Cleanup step with `if: always()`, resources named by run id | Local replay left 0 containers and 0 images. Limits in README. Replay verified earlier, workflow **linted only** |
| 5.9 | Manual, push and PR triggers, minimal permissions, summaries, failed gate fails the job | `workflow_dispatch`, `push`, `pull_request`, `permissions: contents: read`. The gate writes the job summary to `GITHUB_STEP_SUMMARY` | **Linted only** |
| 5.10 | No paid cloud services | None configured | Verified (read) |

## Task 6: Terraform for Azure

| # | Requirement | Implementation | Evidence |
|---|---|---|---|
| 6.1 | Resource group and ACI, configurable region, CPU, memory, image, environment name | `terraform/main.tf`, `variables.tf` | `terraform validate` passed. Verified earlier |
| 6.2 | Unique identifiers, naming prevents collisions | Names `<prefix>-<env>-<run id>-<suffix>`, at most 57 characters | Variable validations exercised with `terraform console`. Verified earlier |
| 6.3 | Restart policy | `restart_policy = "Never"`, `ip_address_type = "None"` | Provider schema checked. Verified earlier |
| 6.4 | Tags: owner, purpose, creation_time, ttl, pipeline_run_id | `main.tf` | Verified earlier |
| 6.5 | Documented metadata contract, shared with the cleanup tool | README "Metadata contract", `time_static` for a stable `creation_time` | `tests/unit/test_metadata_contract.py` checks Terraform text against the CLI constants. Verified (fresh) |
| 6.6 | Design explanations (isolation, naming, image access, credentials, artifacts, remote state, removal, expiry) | README "Azure infrastructure" and "Design notes" | Documentation. Verified (read). Proposals, not tested |
| 6.7 | `fmt -check`, `init -backend=false`, `validate` | Pinned `hashicorp/terraform:1.17.3` image, lock file committed | All three passed, plus negative checks. Verified earlier |
| 6.8 | No `apply`, no real resources | None created, no state or tfvars files | Verified earlier. **No plan or apply ever run** |
| 6.9 | Unvalidated parts documented | README "Validation" and "Incomplete tasks" | Verified (read) |

## Task 7: Cleanup CLI

| # | Requirement | Implementation | Evidence |
|---|---|---|---|
| 7.1 | `argparse` CLI, local JSON input | `tools/cleanup/cli.py`, `examples/azure_resources.json` | Fresh run on the example file. Verified (fresh) |
| 7.2 | `expiration_time = creation_time + TTL`, UTC, independently testable | `tools/cleanup/expiration.py` | 99% or higher coverage on the module. Verified (fresh) |
| 7.3 | Dry run is the default, an explicit flag is required to execute | `--execute` | Dry run: nothing deleted, exit 0. Verified (fresh) |
| 7.4 | Only the intended environment is targeted | Purpose and name-prefix scope checks | Mutation check (disabling scope) was caught by 12 tests. Verified earlier |
| 7.5 | Skip missing or invalid metadata, invalid TTL, and report the reason | `resources.py` classification | Fresh output lists 4 skips with reasons. Verified (fresh) |
| 7.6 | Simulated deletion only | `deletion.py: SimulatedDeleter`, no Azure SDK | `--execute` output shows "deleted (simulated)". Verified (fresh). **Simulated** |
| 7.7 | Report: inspected, active, expired, skipped, candidates, results | `render_report` | Fresh output: inspected 10, out of scope 2, skipped 4, active 1, expired 3, candidates 3. Verified (fresh) |
| 7.8 | Documented exit codes | 0 success, 1 partial failure, 2 invalid input, 3 unexpected failure | Fresh: dry run 0, execute 1. Code 2 verified earlier by CLI cases. **Code 3 only through a mock** |
| 7.9 | Unit tests: expiration, invalid metadata, dry run, explicit execution | `test_cleanup_expiration.py`, `test_cleanup_resources.py`, `test_cleanup_cli.py` | All passed in the fresh 281. Verified (fresh) |

## Task 8: Troubleshooting

| # | Requirement | Implementation | Evidence |
|---|---|---|---|
| 8.1 | Information to collect (13 items) | `docs/troubleshooting.md` section 1 | Verified (read) |
| 8.2 | Classification: product, automation, infrastructure, with examples and steps | Section 2 | Verified (read) |
| 8.3 | Root-cause causes (10) and prioritisation | Section 3 | Verified (read) |
| 8.4 | Metrics with formulas (9) | Section 4 | Verified (read) |
| 8.5 | Exactly two alerts with metric, threshold, window, minimum sample, severity, action; marked as calibratable proposals | Section 5 | Verified (read) |
| 8.6 | Improvements: immediate, short term, long term, no blind retries | Section 6 | Verified (read) |

Task 8 is a written analysis. No monitoring, metrics store or alerting exists.

## Extra (requested after the eight tasks): GitHub Pages artifact site

| Requirement | Implementation | Evidence |
|---|---|---|
| Job triggered when a change is merged to `main` or a PR is approved | `.github/workflows/pages.yml` (`push` to `main`, `pull_request_review` approved with base `main`) | actionlint exit 0. **Never run on GitHub.** The approved-PR deploy may be rejected by the `github-pages` environment rules (untested) |
| Deploys even when tests fail | Test step never fails the job, site and upload steps use `!cancelled()`, deploy job runs unless build was skipped or cancelled | Logic read and linted only. The builder's behaviour on a failing and on an empty run is unit-tested |
| Tabs matching the artifact layout (logs, reports, coverage, ...) | `tools/pages/build_site.py` | 26 unit tests. Site built from a real container run's artifacts and exercised in headless Chrome: all six tabs switch, keyboard and deep link work, both embedded reports load. Verified (fresh) |
| Email after a merge to `main` (push or merged PR) telling whether tests passed or failed, with a link to the deployed report | Notification job (`notify`) in `.github/workflows/pages.yml` (push only, after a successful deploy; `dawidd6/action-send-mail` v24, pinned by commit), `tools/notify/build_email.py` | actionlint exit 0. Renderer: 22 unit tests (both variants, escaping verified by a mutation check, subject safety, URL validation, `GITHUB_OUTPUT` format). **No email was sent; the action and SMTP login were never executed** |
| Two emails with appropriate titles | Success and failure variants (`✅ Tests passed`, `❌ Tests failed`, `⚠️ No test results`) | Unit-tested and both viewed in headless Chrome (the failing one from a synthetic JUnit report, not a real run) |
| Overview only, linked to the full report, styled like the report, credited to the author | Same palette and header as the site, author chip and footer credit, button to `SITE_URL` (default `https://milestone.dvir-levy.dev`) | Viewed in headless Chrome. **Not viewed in real mail clients** (Outlook, Gmail), which render HTML differently |
| Mail username and password in GitHub secrets | `secrets.MAIL_USERNAME`, `secrets.MAIL_PASSWORD`; recipients in the variable `NOTIFY_RECIPIENTS` | Read and linted. The secrets are not created yet, so the job currently warns and sends nothing |

## Cross-cutting requirements

| Requirement | Where | Evidence |
|---|---|---|
| Python 3.12, type hints, Ruff, pinned dependencies | `pyproject.toml`, `requirements*.txt`, `.python-version` | Ruff clean on 59 files. Verified (fresh) |
| Centralised configuration, validated at startup, `.env.dev` and `.env.test`, no `.env.example` | `config.py` | Config tests. Verified (fresh). No example env file exists |
| Centralised logging: UTC, level, component, execution id, console and file, redaction | `logging_config.py`, `utils/sanitize.py` | Fresh log lines show timestamp, level, execution id, logger name. Verified (fresh) |
| Consistent exceptions, original context preserved | `exceptions.py` | Unit tests. Verified (fresh) |
| No credentials committed | Secrets are never read from files. Only `.env.dev` and `.env.test` are committed | **Still to check before submission:** a scan of the final tree |
| README sections | `README.md` | Verified (read). Architecture diagram written in Mermaid and **not rendered or checked** |
| Distinguish implemented, validated, simulated and proposed | README status table, "Incomplete tasks" | Verified (read) |
| Real generated artifacts (reports, screenshots, logs, introductions) | `artifacts/` holds one curated real run (281 passed). Local paths replaced by placeholders, see README | Present on disk and checked (XML and HTML parse, gate passes on it). Not yet added to git (`git add -f artifacts`) |
| AI transcripts: the brief says not to include them | **Overridden at the repository owner's explicit request:** `docs/transcription.md` is a script-generated export of the conversation (user messages, Claude's replies, questions and answers; no tool output or reasoning; paths and email redacted). The assignment PDF itself allows AI tools and asks for no transcript | Generated from the session log and scanned for personal paths and secrets. The owner should read it once before submitting |

## Not done or not verified, in one place

1. GitHub Actions execution (workflow only linted and replayed locally).
2. Docker on a native amd64 host (emulated only).
3. `terraform plan` and `apply`, any Azure resource (not done, by design).
4. Cleanup CLI exit code 3 (mock only).
5. Mermaid diagram rendering.
6. Adding the curated `artifacts/` run to git (`git add -f artifacts`), which is a decision for the repository owner.
