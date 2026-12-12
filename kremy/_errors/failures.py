"""
What an app raises to end a command on purpose: `Fail`, an expected failure (exit 1), and `UsageError`, a command
line only the app can see is wrong (exit 2). Neither is a crash, so neither shows a traceback.

Kept apart from the displays, which load rich: an app imports these at start-up (the package loads only this module
until a display is asked for), and a command that runs never pays for a display.
"""
from enforced import validate
from enforced.data_types import NonEmptyStr

__all__ = ["Fail", "UsageError"]


class Fail(Exception):
    """
    Raised by an app's command to fail on purpose: `error: <message>` on stderr, exit 1, no traceback (with
    `KREMY_DEBUG`, the traceback too).

        >>> def deploy(release: str, /) -> str:
        ...     if not exists(release):
        ...         raise Fail(f"release {release} not found")

    Args:
        message (NonEmptyStr): What went wrong, as the user should read it.

    Raises:
        InvalidDataError: A message that isn't text, or is empty or only whitespace (enforced checks it).
    """
    @validate
    def __init__(self, message: NonEmptyStr) -> None:
        super().__init__(message)
        self.message: str = message
        return


class UsageError(Exception):
    """
    Raised by an app's command when the command line is wrong in a way only the app can see (two flags that can't be
    used together, a date range the wrong way round): `error: <message>`, the usage line and `see: ... --help`, as
    for a mistake kremy finds, exit 2.

    Args:
        message (NonEmptyStr): What is wrong with the command line, and how to fix it.

    Raises:
        InvalidDataError: A message that isn't text, or is empty or only whitespace (enforced checks it).
    """
    @validate
    def __init__(self, message: NonEmptyStr) -> None:
        super().__init__(message)
        self.message: str = message
        return


#* Named by kremy's public path in a traceback (`kremy.Fail`), not the private module.
Fail.__module__ = "kremy"
UsageError.__module__ = "kremy"
