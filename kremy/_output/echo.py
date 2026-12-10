"""
`echo`: print a message always, or only at a verbosity level (`-v`, `-vv`, `-vvv`).

Independent of any app: it reads the level the running `Main` set (`verbosity_level`), and outside a run, or in
an app without verbosity, the level is 0, so a verbose message prints nothing.

It writes only to `sys.stdout` or `sys.stderr`, looked up at each call: whatever replaces them (a test runner, and later
the logging) sees every message.
"""
from .._main_flags.verbosity import verbosity_level
from typing import Literal, TextIO
from enforced import validate
import re
import sys

__all__ = ["echo"]


#* A terminal's escape sequences: colours and styles (`ESC [ ... m`, any other `ESC [ ...`), and `ESC ] ... BEL` links.
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")


@validate
def echo(
    message: object = "",
    verbose: Literal[0, 1, 2, 3] = 0,
    *,
    err: bool | None = None,
    nl: bool = True,
    color: bool | None = None,
    ) -> None:
    """
    Print a message.

    Level 0 is no verbose message: it always prints. A verbose message (1 to 3) prints only when the run's verbosity is
    at least its level: `echo("read 3 files", verbose = 1)` shows with `-v`, `-vv` and `-vvv`; `verbose = 3` shows with
    `-vvv` only.

    Where it goes: stderr when `err` is true, or when `err` isn't given and the message is verbose (diagnostics);
    otherwise stdout.

    Args:
        message (object): What to print, as text (`str(message)`); nothing prints an empty line.
        verbose (Literal[0, 1, 2, 3]): The least verbosity at which it shows: 0 always.
        err (bool | None): `True` stderr, `False` stdout, `None` stderr for a verbose message and stdout otherwise.
        nl (bool): End the line (`False`: the next output follows on the same line).
        color (bool | None): `True` keeps the terminal escape sequences in the message, `False` removes them, `None`
            keeps them only when the destination is a terminal (a pipe or a log gets plain text).

    Raises:
        InvalidDataError: An argument of the wrong type, or a level that isn't 0, 1, 2 or 3 (`True` too), checked by
            enforced where echo is called.
    """
    if verbose > verbosity_level():
        return
    stream = sys.stderr if err or (err is None and verbose > 0) else sys.stdout
    text = str(message)
    if color is False or (color is None and not _is_terminal(stream)):
        text = _ANSI.sub("", text)
    stream.write(text + "\n" if nl else text)
    return


def _is_terminal(stream: TextIO) -> bool:
    """Whether the stream is a terminal: one that can't say (a replacement of `sys.stdout`) is not."""
    isatty = getattr(stream, "isatty", None)
    return bool(callable(isatty) and isatty())
