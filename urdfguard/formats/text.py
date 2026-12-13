"""Stable human-readable text renderer for reports."""

from __future__ import annotations

import json

from urdfguard.report import Issue, Report, Severity


def render_text(report: Report) -> str:
    """Render a report as deterministic UTF-8-friendly text with a final newline."""
    lines: list[str] = []
    for issue in report.issues:
        lines.extend(_render_issue(issue))
    if not lines:
        lines.append("No issues.")

    counts = report.severity_counts
    breakdown = ", ".join(
        f"{severity.value}={counts[severity]}" for severity in Severity
    )
    lines.append(
        f"Summary: {len(report.issues)} issue(s); severity={report.overall_severity}; {breakdown}"
    )
    return "\n".join(lines) + "\n"


def _format_value(value: object) -> str:
    """Format compound values canonically while keeping scalar text readable."""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return str(value)


def _render_issue(issue: Issue) -> list[str]:
    location = str(issue.file)
    if issue.line is not None:
        location += f":{issue.line}"
        if issue.column is not None:
            location += f":{issue.column}"
    assert isinstance(issue.severity, Severity)
    lines = [f"{location}: {issue.severity.value} {issue.rule_code} [{issue.key}]: {issue.message}"]
    if issue.xml_path is not None:
        lines.append(f"  XML path: {issue.xml_path}")
    if issue.attribute is not None:
        lines.append(f"  Attribute: {issue.attribute}")
    if issue.expected is not None:
        lines.append(f"  Expected: {_format_value(issue.expected)}")
    if issue.actual is not None:
        lines.append(f"  Actual: {_format_value(issue.actual)}")
    if issue.consequence is not None:
        lines.append(f"  Consequence: {issue.consequence}")
    if issue.consumer_notes:
        for consumer, note in issue.consumer_notes.items():
            lines.append(f"  Consumer ({consumer}): {note}")
    if issue.fixable:
        lines.append("  Fixable: yes")
    return lines
