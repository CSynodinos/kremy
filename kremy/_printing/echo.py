"""
`echo`: print a message always, or only at a verbosity level (`-v`, `-vv`, `-vvv`).

Independent of any app: it reads the level the running `Main` set (`verbosity_level`), and outside a run, or in
an app without verbosity, the level is 0, so a verbose message prints nothing.

It writes only to `sys.stdout` or `sys.stderr`, looked up at each call: whatever replaces them (a test runner) sees
every message. It is kremy's way to say something that is also logged: with a run's `--log`, what it prints goes to the
log too (`print` never does), and `log_only` logs without printing.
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
    log_only: bool = False,
    markup: bool = False,
    ) -> None:
    """
    Print a message.

    Level 0 is no verbose message: it always prints. A verbose message (1 to 3) prints only when the run's verbosity is
    at least its level: `echo("read 3 files", verbose = 1)` shows with `-v`, `-vv` and `-vvv`; `verbose = 3` shows with
    `-vvv` only.

    Where it goes: stderr when `err` is true, or when `err` isn't given and the message is verbose (diagnostics);
    otherwise stdout. With a run's `--log`, what is printed is logged too: a stdout message at `INFO`, a verbose one at
    `INFO`, any other stderr message at the stderr level (`kremy.log.set_stderr_level`, `ERROR` by default).

    Args:
        message (object): What to print, as text (`str(message)`); nothing prints an empty line.
        verbose (Literal[0, 1, 2, 3]): The least verbosity at which it shows: 0 always.
        err (bool | None): `True` stderr, `False` stdout, `None` stderr for a verbose message and stdout otherwise.
        nl (bool): End the line (`False`: the next output follows on the same line).
        color (bool | None): `True` keeps the terminal escape sequences in the message, `False` removes them, `None`
            keeps them only when the destination is a terminal (a pipe or a log gets plain text).
        log_only (bool): Logged and not printed (with a run's `--log`, when its level is reached; nothing without).
        markup (bool): Read the message as rich markup (`[bold green]done[/]`): coloured on a terminal, plain in a pipe
            or a log (`color` chooses, as for escape sequences). Off, brackets are printed as they are.

    Examples:
        A message on stdout, and a diagnostic on stderr:

            >>> echo("synced 3 files")                        # synced 3 files
            >>> echo("disk almost full", err = True)          # on stderr

        Only when the user asked for more (`-v`, `-vv`, `-vvv`), on stderr:

            >>> echo("reading the file list", verbose = 1)    # shown with -v and up
            >>> echo("a.txt b.txt c.txt", verbose = 2)        # shown with -vv and up

        A line left open, finished by the next message:

            >>> echo("checking... ", nl = False)
            >>> echo("ok")                                    # checking... ok

        In colour, with rich's markup (`markup = True`): coloured on a terminal, plain in a pipe or a log. Brackets that
        are no tag are written `\\[` (without `markup`, they are printed as they are):

            >>> echo("[bold green]done[/] 3 files", markup = True)             # done in bold green on a terminal
            >>> echo("[red]failed:[/] no such file", err = True, markup = True)
            >>> echo("[link=https://example.com]docs[/link]", markup = True)   # a link, where the terminal has them

        Or a `Style`, for text built in code; it renders the text with its terminal codes, which `echo` keeps on a
        terminal and removes in a pipe or a log (`color = True` or `False` to choose):

            >>> from rich.style import Style
            >>> echo(Style(color = "green", bold = True).render("done"))       # done, in bold green on a terminal

        In the log of `--log` only, never printed:

            >>> echo("order sent for 3 apples", log_only = True)

    Raises:
        InvalidDataError: An argument of the wrong type, or a level that isn't 0, 1, 2 or 3 (`True` too), checked by
            enforced where echo is called.
        rich.errors.MarkupError: With `markup`, a closing tag that matches no open one (`[/bold]` alone), naming it.
    """
    if verbose > verbosity_level():
        return
    to_stderr = bool(err or (err is None and verbose > 0))
    logging = _a_run_has_a_log()
    if log_only:
        if logging:
            from .._main_flags.log import log_echo
            log_echo(_markup_without_tags(str(message)) if markup else str(message), to_stderr, verbose > 0, False)
        return
    stream: TextIO | None = sys.stderr if to_stderr else sys.stdout
    keeps_colour = color is True or (color is None and stream is not None and _is_terminal(stream))
    text = str(message)
    if markup:
        text = _markup_as_terminal_codes(text) if keeps_colour else _markup_without_tags(text)
    if not keeps_colour:
        text = _ANSI.sub("", text)
    if stream is not None:                              # a program started with no console has none (`pythonw`)
        stream.write(text + "\n" if nl else text)
    if logging:
        from .._main_flags.log import log_echo
        log_echo(text, to_stderr, verbose > 0, True)
    return


def _a_run_has_a_log() -> bool:
    """Whether a run's log is open: the log's module is loaded only by an app with a log, and never imported here."""
    if "kremy._main_flags.log" not in sys.modules:
        return False
    from .._main_flags.log import any_run_has_a_log
    return any_run_has_a_log()


def _markup_without_tags(text: str) -> str:
    """The text of a message in rich markup, without its tags."""
    from rich.text import Text

    return Text.from_markup(text, emoji = False).plain


def _markup_as_terminal_codes(text: str) -> str:
    """A message in rich markup, as the terminal codes the terminal in use takes (`NO_COLOR` and `TERM` are read)."""
    from rich.console import Console
    from rich.text import Text
    import io

    out = io.StringIO()
    console = Console(file = out, force_terminal = True, color_system = "auto", emoji = False, highlight = False)
    console.print(Text.from_markup(text, emoji = False), end = "", soft_wrap = True)
    return out.getvalue()


def _is_terminal(stream: TextIO) -> bool:
    """Whether the stream is a terminal: one that can't say (a replacement of `sys.stdout`) is not."""
    isatty = getattr(stream, "isatty", None)
    return bool(callable(isatty) and isatty())
