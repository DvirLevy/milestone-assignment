# Troubleshooting the flaky nightly regression

**Scenario.** The nightly regression pipeline fails in about 20% of executions. Different tests fail
each time, and rerunning usually fixes it. The team no longer trusts the results.

**Scope of this document.** This is a written analysis and a proposed plan. It is not a description
of a monitoring system that exists. Where it refers to artifacts this repository already produces
(JUnit XML, HTML report, coverage, execution logs with an execution id, screenshots, image tags
carrying the commit SHA), those are named explicitly. Everything else, including the metrics
pipeline and the alerts, is proposed.

**Guiding principle.** "Rerun fixes it" is a symptom, not a diagnosis. Failures that move between
tests point at something shared (the environment, the runner, a dependency, test ordering or
timing) rather than at one broken test. The first goal is to turn "flaky" into measured,
categorized failures. Only then do fixes get prioritized.

---

## 1. Information to collect first

Collect evidence before changing anything. Changing code first destroys the comparison between
good and bad runs. Order matters: cheap, high-signal data comes first.

| # | Information | Why it matters | Where it comes from |
|---|---|---|---|
| 1 | **Pipeline execution history** (last 30-60 nightly runs: result, attempt number, duration, trigger) | Establishes the real failure rate, the trend, and whether failures began at a specific date | CI run history / API |
| 2 | **Failure patterns across runs** (which tests fail, how often, which are always together, time of day, runner, day of week) | Distinguishes "one flaky test" from "something systemic" | JUnit XML from each run, aggregated |
| 3 | **Stack traces and error messages** | The error class is the fastest classifier: `TimeoutException`, `StaleElementReferenceException`, `ConnectionError`, `AssertionError`, `SessionNotCreatedException` | JUnit XML failure bodies, execution log |
| 4 | **Test execution duration** per test and per run | Slow-then-fail suggests resource pressure or waits expiring. Duration drift shows degradation | JUnit `time` attributes |
| 5 | **Browser logs** (console, driver log, crash messages) | Shows renderer crashes, out-of-memory, blocked resources, JavaScript errors | Chrome and driver logs, screenshots |
| 6 | **Application logs** (the system under test) | Shows server errors, timeouts and deploys happening during the test window | Application log store, correlated by time |
| 7 | **Infrastructure logs** (runner or container logs, container exit code, OOM kills, restarts) | Separates "the test failed" from "the machine failed" | Runner logs, container runtime events |
| 8 | **CPU and memory utilization** during the run | Chrome in a small container is memory-hungry. Starvation causes random timeouts | Runner metrics, container stats |
| 9 | **Network latency and connectivity** (DNS, connect time, error rates to the app and to external APIs) | Distinguishes external dependency trouble from test logic | Request logs, synthetic probes |
| 10 | **Environment configuration** (env vars, flags, base URLs, test data set, seed) | Detects drift between "good" and "bad" runs | Logged at startup. The run header should record it |
| 11 | **Dependency and browser versions** (Python packages, Chrome, ChromeDriver, base image digest) | A silently floating version is a classic cause of sudden flakiness | Image labels, lock files, build logs |
| 12 | **Source commit SHA** of tests and of the application under test | Shows whether failures correlate with a change | Image tag, OCI label, CI context |
| 13 | **Concurrent execution details** (other pipelines at the same time, parallel workers, shared environments, shared accounts or data) | Collisions only appear when runs overlap | CI concurrency data, environment locks |

**What this repository already records.** The Docker image is tagged with the commit SHA and the
run id, and carries OCI labels for the revision and the Chrome version, so items 11 and 12 can be
read from an image. Every run writes an execution log in which each line carries an execution id,
and writes a JUnit XML report, an HTML report, coverage, and screenshots. These are published as
workflow artifacts even when tests fail. What is **not** recorded today: system metrics (item 8),
network probes (item 9), and any aggregation across runs (item 1 and 2 need a script or a store).
These gaps are listed in the improvements below.

### First-day procedure

1. Pull the last 30-60 nightly runs and, for each, record: result, attempt, duration, commit SHA,
   failed test ids, error class.
2. Build one table: test id by run. Sort by failure count.
3. Split the first-attempt result from the rerun result. A run that failed and then passed on rerun
   with an identical commit is, by definition, nondeterministic.
4. Read three failing runs and three passing runs in full, side by side, looking for
   differences in environment, timing and load. Do not start with theories.

---

## 2. Classifying failures

Every failure falls into one of three buckets. Classify each one, because the right owner and the
right fix differ. An unclassified failure becomes "flaky" by default, which is how trust erodes.

### 2.1 Product defects

The system under test behaved incorrectly. The test did its job.

- **Signals.** Deterministic given the same input and state. Reproducible by hand. Application logs
  show an error at the failing moment. The assertion failed on a meaningful value. It started at a
  specific commit or deploy.
- **Examples.** An API returns the wrong status for valid input. A page renders a broken image
  because the backend returns a bad URL. A race in the product produces an inconsistent response
  under load.
- **Investigation.** Reproduce manually or with a minimal script. Check the application logs and
  the deploy history around the failure. Bisect by commit. File a defect with the evidence.

A product defect that appears intermittently (for example a race inside the application) looks
like flakiness. The test is right to fail. Do not "fix" it with retries.

### 2.2 Automation defects

The test code, the framework, or the test data is wrong or fragile.

- **Signals.** The failure is in a wait, a locator, an assumption about ordering or state. It
  changes with timing. The application logs are clean. A slower machine makes it worse. Running
  the test alone passes, but running it after another test fails.
- **Examples.**
  - The test checks that an element is visible, not that the image has actually loaded
    (`naturalWidth > 0`), so it passes or fails depending on network speed.
  - A fixed `sleep` that is long enough on a fast machine and too short on a loaded one.
  - A test depends on data created by another test, or assumes a particular order.
  - A stale element reference after the DOM re-renders.
  - Two tests share one test account and overwrite each other's state.
- **Investigation.** Run the single test repeatedly (for example 50 times) in isolation, then in
  the suite, then in random order. Run it under CPU limits. Read the wait and locator code.

### 2.3 Infrastructure failures

The environment, runner, network or an external dependency failed. Neither the product nor the
test logic is at fault.

- **Signals.** Many unrelated tests fail in the same run, or with the same error class. The failure
  is a connection error, a session creation failure, an out-of-memory kill, a runner timeout, or a
  registry or DNS error. It clusters in time or on one runner. The same test passes on the next run
  with no change.
- **Examples.** The Chrome process is killed because the container ran out of memory. The shared
  memory segment is too small and the renderer crashes. A public API returns 429 or 503. A runner
  is saturated by concurrent jobs. DNS resolution fails intermittently.
- **Investigation.** Check container exit codes and OOM events, runner metrics, and whether failures
  correlate with a specific runner, time, or concurrent job. Look at the external dependency's
  status.

### 2.4 A practical decision procedure

For each failed test, in order:

1. **Is the error in the test infrastructure?** Session not created, browser crashed, connection
   refused, container killed, report missing. If yes: **infrastructure**.
2. **Does it reproduce on demand with the same commit and data?** If yes: **product defect** or a
   deterministic **automation defect**. Compare against application logs to decide which.
3. **Does it depend on timing, order or shared state?** Passes alone, fails in suite, passes on
   rerun: **automation defect**.
4. **Still unclear?** Label it **unclassified** and keep the evidence. Do not label it "flaky" as a
   conclusion. "Flaky" describes a symptom (nondeterministic outcome), never a root cause.

The quality gate in this repository uses the same separation at the pipeline level. Failed tests
are judged against configurable thresholds (exit code 1), while infrastructure problems such as a
missing report, zero executed tests, or errors always fail (exit code 2) regardless of thresholds.
That makes the two categories visible in the CI result rather than mixed together.

---

## 3. Root-cause investigation

With about 20% failure and a different test each time, shared causes are the most likely. The
table lists the candidates, the evidence that supports each, and a cheap way to test it.

| Cause | Typical evidence | How to test |
|---|---|---|
| **Race conditions** (in test or product) | Failure only under load. Passes in isolation. The error depends on which side finishes first | Run in a loop under a CPU limit. Add logging around the racing operations. Compare product logs |
| **Incorrect synchronization** | `TimeoutException`, `StaleElementReferenceException`, `ElementNotInteractable`. A fixed sleep nearby. A check for visibility that stands in for a check for readiness | Replace with an explicit wait on the real condition. Run 50 times on a throttled runner |
| **Shared test state** | Failure depends on test order. Passes alone. Global or module state, shared files, a shared browser | Run in random order and in isolation. Search for module-level mutable state and shared fixtures |
| **Test data collisions** | Duplicate key or "already exists" errors. Failures when two pipelines overlap | Make data unique per run (run id in names). Compare failures against overlapping runs |
| **Resource exhaustion** | Failures late in the run. Chrome crashes. OOM events. Slower tests before failure | Graph memory and CPU over the run. Check container limits and shared memory size |
| **Browser instability** | `SessionNotCreatedException`, "chrome not reachable", "tab crashed", driver/browser version mismatch | Pin and log the versions. Check driver logs. Confirm the sandbox and shared-memory settings |
| **Network instability** | Connection resets, DNS errors, timeouts on calls to the app or to public APIs | Probe latency and error rate from the runner. Compare failing and passing runs |
| **Environment configuration drift** | Failures begin on a date with no code change. Differences in env vars, base image, or unpinned packages | Diff the recorded versions and configuration between a good and a bad run |
| **External dependency failures** | 429, 502, 503, 504 from a third-party API. Failures cluster in time | Check the provider's status and rate limits. Mock the dependency in tests that do not need it live |
| **Excessive parallel execution** | More failures as worker count rises. Memory or CPU saturation. Shared data conflicts | Reduce the worker count and see whether the failure rate drops. Measure per-worker resource usage |

### Prioritizing

Do not fix in the order of "easiest" or "most annoying". Rank by evidence, frequency and impact.

1. **Evidence strength.** Is there a reproduction or a clear log line, or only a theory? Work on
   confirmed causes first. Treat unconfirmed theories as hypotheses to test cheaply.
2. **Frequency.** How many of the failed runs does this cause explain? A single cause behind 12 of
   the 20% outranks five causes behind one failure each. A Pareto view by error class usually shows
   that two or three causes dominate.
3. **Impact.** What does a failure cost? A failure that blocks a release or hides real defects
   outranks one on a low-value test. Consider also the cost to trust. A test that fails often
   teaches the team to ignore red.
4. **Cost to fix and blast radius.** A one-line config change that removes 40% of failures goes
   first. A large refactor goes later, with a plan.
5. **Reversibility.** Prefer changes that are easy to roll back, and change one thing at a time so
   the effect is measurable.

A useful scoring shortcut: `priority = failures_explained x impact / effort`, used only to order
the list, not as precise arithmetic.

---

## 4. Reliability metrics

Define each metric precisely, or different people will compute different numbers. All rates are
computed over a stated window and report their sample size. A rate over very few runs is noise.

Definitions used below: a **run** is one pipeline execution. An **attempt** is one try of a run (the
first attempt is attempt 1, and a rerun is attempt 2). A **test execution** is one test in one
attempt. Tests that are skipped are excluded from pass-rate denominators, consistent with the
quality gate.

| Metric | Formula | Notes |
|---|---|---|
| **First-attempt pass rate** | `runs whose attempt 1 passed / runs` | The honest signal. Reruns must not hide failures. This is the trust metric |
| **Pipeline success rate** | `runs that eventually passed (any attempt) / runs` | Always shown next to the first-attempt rate. A large gap means reruns are masking instability |
| **Flaky test rate** | `tests that both passed and failed on the same commit in the window / tests executed` | "Same commit" is essential: it rules out real regressions. Also track per test: `flaky_runs / executions` |
| **Infrastructure failure rate** | `runs failing for infrastructure reasons / runs` | Needs the classification in section 2. Use the gate's exit code 2 and error classes as the basis |
| **Test execution duration** | Mean and median of per-test and per-run time | Watch the trend. A sudden change signals environment or load change |
| **P95 duration** | The 95th percentile of per-test (or per-run) duration | Catches the slow tail that averages hide. Timeouts are tuned against P95, not the mean |
| **Retry recovery rate** | `failed attempt-1 runs that passed on rerun / failed attempt-1 runs` | A high value is evidence of nondeterminism, not of a healthy suite. It quantifies the "rerun fixes it" symptom |
| **Resource utilization** | Peak and P95 of CPU and memory per run, as a share of the limit | Sustained P95 memory near the limit predicts browser crashes |
| **Mean time to recovery (MTTR)** | `mean(time from first failing run to next passing run on the same cause)` | Measures how fast the team restores a green pipeline after a real failure |

Note that "pass rate" in the quality gate in this repository is a per-run threshold
(`passed / executed`). It is different from the first-attempt pass rate above, which is a
trend metric across many runs.

Targets are not set here on purpose. They should come from the baseline measured in the first
weeks, then be tightened.

---

## 5. Alerts

Exactly two alerts are proposed. More alerts would create noise. Too much noise would repeat the
original problem of results the team ignores.

**The thresholds are initial proposals.** They are not derived from this project's data. They
should be calibrated against historical execution data: measure the baseline for a few weeks, then
set the thresholds so that normal variation does not page anyone while a real change does.

### Alert 1: first-attempt pipeline failure rate

| Field | Value |
|---|---|
| **Metric** | First-attempt pipeline failure rate = `1 - first-attempt pass rate` |
| **Threshold** | Greater than **10%** |
| **Evaluation window** | The last **20** nightly executions |
| **Minimum sample size** | 20 executions. Below that, do not evaluate (avoids alerting on one or two failures) |
| **Severity** | **Warning** at above 10%. Escalate to **High** if above 20% or if the trend rises over two consecutive evaluations |
| **Recommended action** | Open an investigation using sections 1-3. Classify the failures in the window. Freeze new test additions to the nightly suite until the cause is understood. Track the rate until it returns under the threshold for a full window |

**Rationale.** It measures the symptom that damages trust directly, and it counts the first
attempt, so reruns cannot hide it. With a 20-run window, a rate above 10% means at least three
failed first attempts. The scenario's 20% would be four failures out of twenty, so this alert
would have fired long before the team lost confidence.

### Alert 2: infrastructure failure rate

| Field | Value |
|---|---|
| **Metric** | Infrastructure-related failure rate = `runs failing for infrastructure reasons / runs` (session not created, browser crash, container killed or OOM, runner timeout, report missing, dependency unreachable) |
| **Threshold** | Greater than **5%** |
| **Evaluation window** | The last **20** nightly executions |
| **Minimum sample size** | 20 executions |
| **Severity** | **High**. Infrastructure problems affect every test and hide real results, and they are usually fixable by the platform owner |
| **Recommended action** | Route to the owner of the runners and images, not to test authors. Check runner and container resources, image and browser version changes, network and registry health, and concurrent load. Compare failing and passing runs by runner and time. Fix or scale the environment before touching tests |

**Rationale.** Infrastructure failures are classified separately because they need a different
owner and fix. Their threshold is lower than the first alert because a healthy environment should
almost never fail for its own reasons. A failure of this kind also invalidates the test results of
that run.

The two alerts work together: when alert 1 fires and alert 2 does not, suspect automation or
product defects. When alert 2 fires, look at the environment first.

---

## 6. Improvements

Retries are **not** proposed as a fix. A blind retry converts a nondeterministic failure into a
quiet pass, hides real defects, and lowers the value of the whole suite. If a retry mechanism is
ever used, it should be a temporary, visible, bounded quarantine: each retried test is recorded
and counted in the flaky-rate metric, and has an owner and a deadline.

### Immediate stabilization (days)

- **Measure before fixing.** Stand up the history table (section 1). Record the first-attempt and
  rerun outcomes separately.
- **Capture evidence on every failure.** Publish JUnit, logs, screenshots and the browser and driver
  logs even when the run fails. (This repository already publishes artifacts with `if: !cancelled()`.)
- **Record the environment at the start of each run**: versions of Chrome, the driver, Python
  packages, the image digest, the commit SHA, and the seed. Log them in the run header.
- **Pin everything that floats**: base image by digest, browser and driver versions together,
  Python dependencies. This repository pins the dependencies and Chrome for Testing with a matching
  driver, so a version drift is not a hidden cause.
- **Check the container limits**: memory, shared memory (`--shm-size` or the `--disable-dev-shm-usage`
  flag), CPU. Chrome in a starved container is a common source of random failures.
- **Remove fixed sleeps** and replace each with an explicit wait on a real condition.
- **Quarantine the worst offenders visibly**: move the top failing tests to a separate, non-blocking
  job that is still run and reported, so the main gate regains meaning while they are fixed.
- **Reduce parallelism temporarily** to test whether concurrency is the cause.

### Short term (weeks)

- **Automate classification**: map error classes and exit codes to product, automation or
  infrastructure, and report the split per run.
- **Fix the confirmed causes in priority order** (section 3), one change at a time, and verify each
  by repeated runs (for example 50 consecutive passes in the CI environment) before closing it.
- **Isolate test data and state**: unique names per run, no shared accounts, no order dependence.
  Run the suite in random order regularly to expose hidden coupling.
- **Collect resource metrics** (CPU, memory, shared memory) per run and store them with the run.
- **Mock or stub external dependencies** in tests that do not need them live, and keep a small set
  of live checks. This repository's unit tests already use mocked HTTP and only the API tests
  call the real service.
- **Add a stress job**: run the suite in a loop, on a constrained runner, on a schedule, to find
  flakiness before it shows up in the nightly run.
- **Implement the two alerts** from section 5 and the dashboard-free report (a scheduled job that
  computes the metrics from stored JUnit files is enough).

### Long term (quarters)

- **A test-results store and analytics**: keep all runs and compute the metrics continuously, with
  per-test flakiness history, trend views, and automatic issue creation for a test that crosses a
  flakiness threshold.
- **Ephemeral, isolated environments per run** (for example one container group per pipeline run,
  removed afterwards), so runs cannot interfere with each other. The Terraform and cleanup work in
  this repository sketches that direction, but it is validated only, not deployed.
- **Dedicated, right-sized runners** with reserved CPU and memory and no noisy neighbours.
- **Test architecture**: move logic from slow UI tests down to API and unit tests, keep the UI
  suite small and focused, and design for testability (stable test ids, readiness signals).
- **Observability in the product**: correlation ids passed from tests to the application so a
  failing step can be traced to the exact server-side request and logs.
- **Ownership and a flakiness policy**: every test has an owner, a flaky test has a deadline to be
  fixed or deleted, and the rule that red means "act" is enforced by process.

---

## 7. How these ideas map to this repository

| Concept | In this repository | Status |
|---|---|---|
| Separate test failures from infrastructure failures | `tools/quality_gate.py` exit codes 1 and 2 | Implemented, replayed locally. Not run on GitHub |
| Evidence on failure | JUnit, HTML, coverage, logs, screenshots uploaded with `if: !cancelled()` | Implemented in the workflow. Not run on GitHub |
| Traceability of the environment | Image tagged with the commit SHA and the run id, OCI labels, pinned Chrome and driver | Implemented, validated by a local build |
| Deterministic tests | Injected random generator and optional seed, hermetic unit tests, explicit waits, no sleeps | Implemented and tested |
| No hidden retries | HTTP retries only for idempotent requests on transient statuses. No test-level retries | Implemented |
| Cross-run history, metrics, alerts | None | **Proposed only** |
| Resource and network telemetry | None | **Proposed only** |
