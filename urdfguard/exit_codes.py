"""Public process exit codes used by the CLI."""

from enum import IntEnum


class ExitCode(IntEnum):
    """Stable exit-code contract for scripts and CI."""

    PASS = 0
    WARNING = 1
    ERROR = 2
    INPUT_ERROR = 3
    FIX_REFUSED = 4
