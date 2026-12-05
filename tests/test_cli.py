"""Smoke tests for the initial CLI scaffold."""

from typer.testing import CliRunner

from urdfguard.cli import app
from urdfguard.exit_codes import ExitCode


def test_help_exits_successfully_and_lists_commands() -> None:
    result = CliRunner().invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "check" in result.stdout
    assert "fix" in result.stdout
    assert "rules" in result.stdout
    assert "compat" in result.stdout


def test_exit_code_contract() -> None:
    assert [int(code) for code in ExitCode] == [0, 1, 2, 3, 4]
