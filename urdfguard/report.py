"""Deterministic issue and report models shared by report writers."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType

type JSONValue = str | int | float | bool | None | list[JSONValue] | dict[str, JSONValue]


class Severity(StrEnum):
    """Supported finding severities and their display values."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"
    SKIPPED = "skipped"


_SEVERITY_ORDER = {
    Severity.ERROR: 0,
    Severity.WARNING: 1,
    Severity.INFO: 2,
    Severity.SKIPPED: 3,
}


@dataclass(frozen=True)
class Issue:
    """One deterministic, source-located validation finding."""

    severity: Severity | str
    file: str | Path
    line: int | None
    column: int | None
    rule_code: str
    key: str
    message: str
    xml_path: str | None = None
    attribute: str | None = None
    expected: JSONValue = None
    actual: JSONValue = None
    consequence: str | None = None
    fixable: bool = False
    consumer_notes: Mapping[str, str] | None = None

    def __post_init__(self) -> None:
        try:
            normalized_severity = Severity(self.severity)
        except ValueError as exc:
            raise ValueError(f"unsupported issue severity: {self.severity!r}") from exc
        object.__setattr__(self, "severity", normalized_severity)
        object.__setattr__(self, "file", str(self.file))
        if self.line is not None and self.line < 1:
            raise ValueError("line must be a positive integer or None")
        if self.column is not None and self.column < 1:
            raise ValueError("column must be a positive integer or None")
        notes = {} if self.consumer_notes is None else dict(self.consumer_notes)
        object.__setattr__(self, "consumer_notes", MappingProxyType(dict(sorted(notes.items()))))

    def to_dict(self) -> dict[str, JSONValue]:
        """Return a JSON-compatible mapping with a stable set of fields."""
        assert isinstance(self.severity, Severity)
        assert isinstance(self.file, str)
        return {
            "severity": self.severity.value,
            "file": self.file,
            "line": self.line,
            "column": self.column,
            "rule_code": self.rule_code,
            "key": self.key,
            "message": self.message,
            "xml_path": self.xml_path,
            "attribute": self.attribute,
            "expected": self.expected,
            "actual": self.actual,
            "consequence": self.consequence,
            "fixable": self.fixable,
            "consumer_notes": dict(self.consumer_notes or {}),
        }


def _issue_order(issue: Issue) -> tuple[object, ...]:
    """Sort by the public key, then canonical payload to break exact-key ties."""
    assert isinstance(issue.severity, Severity)
    primary = (
        _SEVERITY_ORDER[issue.severity],
        str(issue.file),
        issue.line or 0,
        issue.column or 0,
        issue.rule_code,
        issue.key,
    )
    # The public sort contract ends at key. A canonical final key makes reports
    # deterministic even if callers supply distinct issues with the same key.
    payload = tuple((name, repr(value)) for name, value in sorted(issue.to_dict().items()))
    return (*primary, payload)


@dataclass(frozen=True)
class Report:
    """An immutable report whose issues are ordered at construction time."""

    issues: tuple[Issue, ...]

    def __init__(self, issues: Iterable[Issue] = ()) -> None:
        object.__setattr__(self, "issues", tuple(sorted(issues, key=_issue_order)))

    @property
    def severity_counts(self) -> Mapping[Severity, int]:
        """Count every supported severity, including zero-count categories."""
        counts = Counter(issue.severity for issue in self.issues)
        return MappingProxyType({severity: counts[severity] for severity in Severity})

    @property
    def overall_severity(self) -> str:
        """Return the highest report severity, ``skipped`` or ``pass`` as needed."""
        present = {issue.severity for issue in self.issues}
        for severity in (Severity.ERROR, Severity.WARNING, Severity.INFO, Severity.SKIPPED):
            if severity in present:
                return severity.value
        return "pass"

    def summary_dict(self) -> dict[str, JSONValue]:
        """Return the stable, version-independent severity summary."""
        return {
            "total": len(self.issues),
            "severity": self.overall_severity,
            "by_severity": {
                severity.value: count for severity, count in self.severity_counts.items()
            },
        }

    def to_dict(self) -> dict[str, JSONValue]:
        """Return the versioned JSON report document."""
        return {
            "schema_version": 1,
            "summary": self.summary_dict(),
            "issues": [issue.to_dict() for issue in self.issues],
        }
