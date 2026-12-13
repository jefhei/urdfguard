"""Stable versioned JSON renderer for reports."""

from __future__ import annotations

import json

from urdfguard.report import Report


def render_json(report: Report) -> str:
    """Render a versioned report as deterministic, human-readable JSON."""
    return json.dumps(
        report.to_dict(),
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        indent=2,
    ) + "\n"
