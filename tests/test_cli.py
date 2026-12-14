"""Smoke tests for the initial CLI scaffold."""

from pathlib import Path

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


def test_check_accepts_repeatable_package_options(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        app,
        [
            "check",
            "robot.urdf",
            "--package-path",
            f"one={tmp_path}",
            "--package-path",
            f"two={tmp_path}",
            "--search-root",
            str(tmp_path),
            "--search-root",
            str(tmp_path),
        ],
    )

    assert result.exit_code == int(ExitCode.INPUT_ERROR)
    assert "check robot.urdf: not implemented yet" in result.stderr


def test_exit_code_contract() -> None:
    assert [int(code) for code in ExitCode] == [0, 1, 2, 3, 4]
