"""Tests for ordered issue/report models and deterministic writers."""

import json
from pathlib import Path

import pytest

from urdfguard.formats.json_report import render_json
from urdfguard.formats.text import render_text
from urdfguard.report import Issue, Report, Severity


def _issue(
    severity: str,
    file: str,
    line: int | None,
    column: int | None,
    rule_code: str,
    key: str,
    message: str,
) -> Issue:
    return Issue(
        severity=severity,
        file=file,
        line=line,
        column=column,
        rule_code=rule_code,
        key=key,
        message=message,
    )


def test_report_orders_issues_by_severity_and_stable_source_key() -> None:
    report = Report(
        [
            _issue("warning", "z.urdf", 2, 1, "URDF010", "z", "last"),
            _issue("error", "b.urdf", 3, 4, "URDF020", "b", "second"),
            _issue("error", "a.urdf", 8, 2, "URDF030", "c", "first file"),
            _issue("error", "a.urdf", 2, 7, "URDF010", "a", "first line"),
        ]
    )

    assert [issue.key for issue in report.issues] == ["a", "c", "b", "z"]
    assert report.overall_severity == "error"


def test_report_severity_rollup_counts_all_categories() -> None:
    report = Report(
        [
            _issue("warning", "robot.urdf", 3, None, "URDF001", "joint", "warning"),
            _issue("skipped", "robot.urdf", None, None, "URDF002", "mesh", "skipped"),
            _issue("warning", "robot.urdf", 5, None, "URDF003", "link", "warning"),
        ]
    )

    assert report.severity_counts == {
        Severity.ERROR: 0,
        Severity.WARNING: 2,
        Severity.INFO: 0,
        Severity.SKIPPED: 1,
    }
    assert report.summary_dict() == {
        "total": 3,
        "severity": "warning",
        "by_severity": {"error": 0, "warning": 2, "info": 0, "skipped": 1},
    }


def test_empty_report_is_explicit_and_writers_are_deterministic() -> None:
    empty = Report()
    assert empty.overall_severity == "pass"
    assert render_text(empty) == (
        "No issues.\n"
        "Summary: 0 issue(s); severity=pass; error=0, warning=0, info=0, skipped=0\n"
    )

    issue = Issue(
        severity="error",
        file=Path("robot.urdf"),
        line=12,
        column=5,
        rule_code="URDF001",
        key="joint:arm/axis",
        message="Axis is not unit length.",
        xml_path="/robot/joint[1]/axis",
        attribute="xyz",
        expected="unit vector",
        actual="0 0 2",
        consequence="Torque calculations will be scaled incorrectly.",
        fixable=True,
        consumer_notes={"MuJoCo": "normalizes axes", "Gazebo": "uses the declared magnitude"},
    )
    report = Report([issue])
    text = render_text(report)
    rendered_json = render_json(report)

    assert text == render_text(report)
    assert "robot.urdf:12:5: error URDF001 [joint:arm/axis]: Axis is not unit length." in text
    assert "Consequence: Torque calculations will be scaled incorrectly." in text
    assert "Consumer (Gazebo): uses the declared magnitude" in text
    assert "Fixable: yes" in text
    assert rendered_json == render_json(report)
    decoded = json.loads(rendered_json)
    assert decoded["schema_version"] == 1
    assert decoded["summary"]["by_severity"]["error"] == 1
    assert decoded["issues"][0]["xml_path"] == "/robot/joint[1]/axis"
    assert decoded["issues"][0]["consumer_notes"] == {
        "Gazebo": "uses the declared magnitude",
        "MuJoCo": "normalizes axes",
    }
    assert rendered_json.endswith("\n")


def test_text_writer_canonicalizes_compound_values() -> None:
    base = {
        "severity": "warning",
        "file": "robot.urdf",
        "line": 1,
        "column": None,
        "rule_code": "URDF001",
        "key": "link",
        "message": "Check values.",
    }
    left = Report([Issue(**base, expected={"z": 1, "a": 2})])
    right = Report([Issue(**base, expected={"a": 2, "z": 1})])

    assert render_text(left) == render_text(right)
    assert "Expected: {\"a\":2,\"z\":1}" in render_text(left)


def test_issue_rejects_unknown_severity_and_invalid_source_coordinates() -> None:
    with pytest.raises(ValueError, match="unsupported issue severity"):
        _issue("fatal", "robot.urdf", 1, 1, "URDF999", "x", "bad")
    with pytest.raises(ValueError, match="line must be a positive integer"):
        _issue("error", "robot.urdf", 0, None, "URDF001", "x", "bad line")
    with pytest.raises(ValueError, match="column must be a positive integer"):
        _issue("error", "robot.urdf", 1, 0, "URDF001", "x", "bad column")
