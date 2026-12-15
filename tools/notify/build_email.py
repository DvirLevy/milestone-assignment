"""Build the CI notification email (one design, a success and a failure variant).

The email carries the Overview of one run only (verdict, totals, failed tests, run metadata) and
a button to the full report site. It is styled like that site: inline CSS and table layout,
because mail clients drop ``<style>`` blocks and never run scripts. It makes no external request
(no images, no tracking pixels).

This module only renders the message. Sending is done by the workflow, so nothing is ever sent
from a local run. Standard library only.
"""

import argparse
import html
import os
import sys
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from tools.pages.build_site import (
    AUTHOR,
    COVERAGE_XML,
    JUNIT,
    FailedCase,
    RunInfo,
    author_initials,
    load_totals,
    overview_metrics,
    read_coverage_percent,
    read_failures,
    run_verdict,
)

EXIT_OK = 0
EXIT_BAD_INPUT = 2

APP_NAME = "BriefCam Automation"
KIND_SUCCESS = "success"
KIND_FAILURE = "failure"
MAX_FAILURES_LISTED = 10
MAX_MESSAGE_CHARS = 160
TILES_PER_ROW = 4

FONT = "'Bricolage Grotesque','Segoe UI','Helvetica Neue',Arial,sans-serif"
MONO = "ui-monospace,Menlo,Consolas,monospace"
# Palette of the full report site (taken from the Milestone design tokens used there).
MIDNIGHT = "#081927"
MIDNIGHT_LIGHT = "#1c2b38"
BLUE = "#0099da"
COBALT = "#0c62ad"
SKY = "#d4edfc"
LIGHT_GRAY = "#f7f7f7"
MISTY = "#eceef0"
MEDIUM_GRAY = "#ced3d7"
GRANITE = "#7c8b95"
DARK = "#252829"
PASS_BG = "#1f7a40"
ERROR_BG = "#e52343"


@dataclass(frozen=True)
class Email:
    """A rendered notification: ``kind`` is ``success`` or ``failure``."""

    kind: str
    subject: str
    html: str
    text: str


@dataclass(frozen=True)
class _Content:
    """Everything the two renderers need, computed once."""

    kind: str
    title: str
    detail: str
    icon: str
    metrics: list[tuple[str, str]]
    failures: list[FailedCase]
    rows: list[tuple[str, str, str]]  # label, plain text, url ("" when not a link)
    site_url: str


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def _one_line(text: str) -> str:
    """Collapse whitespace so a value can never add a header line to the subject."""
    return " ".join(text.split())


def _check_site_url(url: str) -> str:
    if not url.startswith(("https://", "http://")) or any(c.isspace() for c in url):
        raise ValueError(f"site URL must be an http(s) URL without spaces, got {url!r}")
    return url


def _content(
    artifacts: Path,
    info: RunInfo,
    actor: str,
    site_url: str,
    now: datetime,
) -> _Content:
    totals = load_totals(artifacts / JUNIT)
    css, verdict_text = run_verdict(totals, info.pytest_exit_code)
    failures = read_failures(artifacts / JUNIT) if totals is not None else []
    coverage = read_coverage_percent(artifacts / COVERAGE_XML) if totals is not None else None
    metrics = overview_metrics(totals, coverage) if totals is not None else []

    if css == "pass" and totals is not None:
        kind, title, icon = KIND_SUCCESS, "Tests passed", "✅"
        detail = f"All {totals.passed} tests passed."
    elif css == "unknown":
        kind, title, icon = KIND_FAILURE, "No test results", "⚠️"
        detail = verdict_text
    else:
        kind, title, icon = KIND_FAILURE, "Tests failed", "❌"
        detail = f"{len(failures)} failed or errored." if failures else verdict_text.capitalize()

    rows: list[tuple[str, str, str]] = []
    if info.commit:
        rows.append(("Commit", info.commit[:12], info.commit_url))
    if info.branch:
        rows.append(("Branch", info.branch, ""))
    if info.event:
        rows.append(("Trigger", info.event, ""))
    if actor:
        rows.append(("Triggered by", actor, ""))
    if info.run_id:
        rows.append(("Workflow run", info.run_id, info.run_url))
    rows.append(("Generated (UTC)", now.strftime("%Y-%m-%d %H:%M:%S"), ""))
    return _Content(kind, title, detail, icon, metrics, failures, rows, site_url)


def _subject(content: _Content, info: RunInfo) -> str:
    where = info.branch or "main"
    if info.commit:
        where = f"{where}@{info.commit[:7]}"
    return _one_line(f"{content.icon} {content.title} · {APP_NAME} · {where}")


def _tile(label: str, value: str) -> str:
    return (
        f'<td width="25%" valign="top" style="padding:4px;">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'bgcolor="{LIGHT_GRAY}" style="background:{LIGHT_GRAY};border-left:4px solid {BLUE};">'
        f'<tr><td style="padding:10px 12px;font-family:{FONT};">'
        f'<div style="font-size:22px;font-weight:700;line-height:1.2;color:{COBALT};">'
        f"{_e(value)}</div>"
        f'<div style="font-size:11px;letter-spacing:.04em;text-transform:uppercase;'
        f'color:{GRANITE};">{_e(label)}</div></td></tr></table></td>'
    )


def _tiles(metrics: Sequence[tuple[str, str]]) -> str:
    rows = []
    for start in range(0, len(metrics), TILES_PER_ROW):
        chunk = list(metrics[start : start + TILES_PER_ROW])
        cells = "".join(_tile(label, value) for label, value in chunk)
        cells += '<td width="25%"></td>' * (TILES_PER_ROW - len(chunk))
        rows.append(f"<tr>{cells}</tr>")
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0">'
        + "".join(rows)
        + "</table>"
    )


def _failure_list(failures: Sequence[FailedCase]) -> str:
    if not failures:
        return ""
    items = []
    for case in failures[:MAX_FAILURES_LISTED]:
        message = case.message[:MAX_MESSAGE_CHARS]
        items.append(
            f'<li style="margin:0 0 8px;"><span style="font-family:{MONO};font-size:12px;'
            f'background:{SKY};color:#023852;padding:1px 6px;border-radius:4px;">'
            f'{_e(case.name)}</span> <span style="color:{GRANITE};">({_e(case.kind)})'
            f"{': ' + _e(message) if message else ''}</span></li>"
        )
    more = len(failures) - MAX_FAILURES_LISTED
    if more > 0:
        items.append(f'<li style="margin:0;">... and {more} more in the full report</li>')
    return (
        f'<h3 style="margin:24px 0 10px;font-size:16px;color:{MIDNIGHT};">'
        f"Failed tests ({len(failures)})</h3>"
        f'<ul style="margin:0;padding-left:20px;font-size:14px;color:{DARK};">{"".join(items)}</ul>'
    )


def _meta_table(rows: Sequence[tuple[str, str, str]]) -> str:
    lines = []
    for label, value, url in rows:
        shown = f'<a href="{_e(url)}" style="color:{COBALT};">{_e(value)}</a>' if url else _e(value)
        lines.append(
            f'<tr><td style="padding:5px 24px 5px 0;color:{GRANITE};font-size:14px;">'
            f'{_e(label)}</td><td style="padding:5px 0;font-size:14px;color:{DARK};">{shown}</td>'
            "</tr>"
        )
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" style="margin-top:24px;">'
        + "".join(lines)
        + "</table>"
    )


def _render_html(content: _Content, subject: str) -> str:
    banner = PASS_BG if content.kind == KIND_SUCCESS else ERROR_BG
    heading = f"{content.title}"
    preheader = f"{content.title}. {content.detail} Open the full report for logs and coverage."
    initials = author_initials()
    metrics = _tiles(content.metrics) if content.metrics else ""
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light">'
        f"<title>{_e(subject)}</title></head>"
        f'<body style="margin:0;padding:0;background:{LIGHT_GRAY};font-family:{FONT};">'
        '<div style="display:none;max-height:0;overflow:hidden;opacity:0;">'
        f"{_e(preheader)}</div>"
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'bgcolor="{LIGHT_GRAY}"><tr><td align="center" style="padding:24px 12px;">'
        '<table role="presentation" width="600" cellpadding="0" cellspacing="0" '
        'style="width:100%;max-width:600px;">'
        # Header: the site's dark band, with the author chip.
        f'<tr><td bgcolor="{MIDNIGHT}" style="background:{MIDNIGHT};padding:26px 28px;'
        f'border-radius:8px 8px 0 0;"><table role="presentation" width="100%" cellpadding="0" '
        'cellspacing="0"><tr><td valign="middle">'
        f'<div style="font-family:{FONT};font-size:22px;font-weight:700;color:#ffffff;">'
        f"{_e(APP_NAME)}</div>"
        f'<div style="font-family:{FONT};font-size:14px;color:{MEDIUM_GRAY};margin-top:4px;">'
        "Automation run notification</div></td>"
        '<td align="right" valign="middle"><table role="presentation" cellpadding="0" '
        f'cellspacing="0"><tr><td width="42" height="42" align="center" bgcolor="{COBALT}" '
        f'style="background:{COBALT};border-radius:21px;color:#ffffff;font-family:{FONT};'
        f'font-weight:800;font-size:15px;">{_e(initials)}</td>'
        f'<td style="padding-left:10px;font-family:{FONT};">'
        f'<div style="font-size:10px;letter-spacing:.14em;text-transform:uppercase;'
        f'color:{MEDIUM_GRAY};">Developed by</div>'
        f'<div style="font-size:15px;font-weight:700;color:#ffffff;">{_e(AUTHOR)}</div>'
        "</td></tr></table></td></tr></table></td></tr>"
        # Verdict banner.
        f'<tr><td bgcolor="{banner}" style="background:{banner};padding:20px 28px;'
        f'font-family:{FONT};color:#ffffff;">'
        f'<div style="font-size:24px;font-weight:700;">{_e(content.icon)} {_e(heading)}</div>'
        f'<div style="font-size:14px;margin-top:4px;">{_e(content.detail)}</div></td></tr>'
        # Body: overview only.
        f'<tr><td bgcolor="#ffffff" style="background:#ffffff;padding:24px 24px 28px;'
        f'font-family:{FONT};color:{DARK};border-radius:0 0 8px 8px;">'
        f"{metrics}{_failure_list(content.failures)}{_meta_table(content.rows)}"
        '<table role="presentation" cellpadding="0" cellspacing="0" style="margin-top:28px;">'
        f'<tr><td bgcolor="{COBALT}" style="background:{COBALT};border-radius:6px;">'
        f'<a href="{_e(content.site_url)}" style="display:inline-block;padding:14px 28px;'
        f'font-family:{FONT};font-size:16px;font-weight:700;color:#ffffff;text-decoration:none;">'
        "Open the full report</a></td></tr></table>"
        f'<p style="margin:12px 0 0;font-size:13px;color:{GRANITE};">Logs, coverage, screenshots '
        f'and the introductions are on the report site: <a href="{_e(content.site_url)}" '
        f'style="color:{COBALT};">{_e(content.site_url)}</a></p></td></tr>'
        # Credit footer.
        f'<tr><td align="center" style="padding:18px 12px;font-family:{FONT};font-size:13px;'
        f'color:{GRANITE};">Designed &amp; developed by <strong style="color:{COBALT};">'
        f"{_e(AUTHOR)}</strong> &middot; BriefCam automation assignment</td></tr>"
        "</table></td></tr></table></body></html>\n"
    )


def _render_text(content: _Content) -> str:
    lines = [f"{content.title}", content.detail, ""]
    lines += [f"{label}: {value}" for label, value in content.metrics]
    if content.failures:
        lines += ["", f"Failed tests ({len(content.failures)}):"]
        lines += [f"- {c.name} ({c.kind})" for c in content.failures[:MAX_FAILURES_LISTED]]
        more = len(content.failures) - MAX_FAILURES_LISTED
        if more > 0:
            lines.append(f"... and {more} more in the full report")
    lines.append("")
    lines += [
        f"{label}: {value}" + (f" ({url})" if url else "") for label, value, url in content.rows
    ]
    lines += ["", f"Full report: {content.site_url}", "", f"Designed & developed by {AUTHOR}"]
    return "\n".join(lines) + "\n"


def build_email(
    artifacts: Path,
    info: RunInfo,
    site_url: str,
    actor: str = "",
    now: datetime | None = None,
) -> Email:
    """Render the success or failure email for one run. Missing artifacts give a failure email."""
    content = _content(artifacts, info, actor, _check_site_url(site_url), now or datetime.now(UTC))
    subject = _subject(content, info)
    return Email(content.kind, subject, _render_html(content, subject), _render_text(content))


def write_github_output(path: Path, email: Email) -> None:
    """Append the email as step outputs (multi-line values use a delimiter that cannot occur)."""
    delimiter = f"EOF_{uuid.uuid4().hex}"
    if delimiter in email.html or delimiter in email.text:
        raise RuntimeError("output delimiter collided with the content")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"kind={email.kind}\nsubject={email.subject}\n")
        for name, value in (("html", email.html), ("text", email.text)):
            handle.write(f"{name}<<{delimiter}\n{value}\n{delimiter}\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts"))
    parser.add_argument("--site-url", required=True, help="Link to the full report site")
    parser.add_argument("--pytest-exit-code", default="", help="Exit code of the pytest run")
    parser.add_argument("--github-output", type=Path, help="GITHUB_OUTPUT file to append to")
    parser.add_argument("--output-dir", type=Path, help="Also write email.html/.txt here")
    return parser


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    """CLI entry point. Always renders an email (a failure one if results are missing)."""
    args = build_parser().parse_args(argv)
    environ = os.environ if env is None else env
    info = RunInfo.from_env(environ, args.pytest_exit_code)
    try:
        email = build_email(args.artifacts, info, args.site_url, environ.get("GITHUB_ACTOR", ""))
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_BAD_INPUT
    if args.github_output:
        write_github_output(args.github_output, email)
    if args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        (args.output_dir / "email.html").write_text(email.html, encoding="utf-8")
        (args.output_dir / "email.txt").write_text(email.text, encoding="utf-8")
    print(f"Email rendered: {email.kind}: {email.subject}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
