"""Typer command-line interface scaffold."""

from pathlib import Path
from typing import Annotated

import typer

from urdfguard.exit_codes import ExitCode

app = typer.Typer(
    help="Offline structural and physical checks for robot descriptions.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)
rules_app = typer.Typer(help="Inspect validation rules.", no_args_is_help=True)
app.add_typer(rules_app, name="rules")


def _not_implemented(command: str) -> None:
    typer.echo(f"urdfguard {command}: not implemented yet", err=True)
    raise typer.Exit(code=ExitCode.INPUT_ERROR)


@app.command()
def check(
    path: Annotated[Path, typer.Argument(help="URDF or xacro description to check.")],
) -> None:
    """Check a robot description."""
    _not_implemented(f"check {path}")


@app.command()
def fix(
    path: Annotated[Path, typer.Argument(help="URDF description to fix into a new file.")],
) -> None:
    """Propose safe corrections without changing the input file."""
    _not_implemented(f"fix {path}")


@rules_app.command("list")
def list_rules() -> None:
    """List the registered validation rules."""
    typer.echo("No rules are registered yet.")


@app.command()
def compat(
    path: Annotated[Path, typer.Argument(help="URDF or xacro description to inspect.")],
) -> None:
    """Show consumer compatibility information."""
    _not_implemented(f"compat {path}")


def main() -> None:
    """Run the command-line application."""
    app()
