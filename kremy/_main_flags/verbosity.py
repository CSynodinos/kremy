"""
Verbosity: the level of a run (`-v`, `-vv`, `-vvv`), and the flag `Main(..., verbosity = True)` gives an app.

The level is a context variable, set when a run has read its command line and put back when the run ends, so anything
printing a verbose message (`echo`) reads it without knowing the app. A thread the command starts has no context of the
run: it is given the level of the only run in progress, as its lines are given to the only log open. The flag is kremy's
(`kept`): no command takes it as a parameter.
"""
from .._spec import Entry, Flag
from contextvars import ContextVar
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from .kept import KeptFlag


__all__ = ["change_verbosity", "kept_verbosity", "restore_verbosity", "set_verbosity", "verbosity_level"]


class _RunLevel:
    """The level of one run, while the run lasts."""
    __slots__ = ("level",)

    def __init__(self, level: int) -> None:
        self.level = level
        return


_run_level: ContextVar[_RunLevel | None] = ContextVar("kremy_verbosity_level", default = None)
#* The runs in progress, in every thread: what a thread that is in none of them reads, when there is only one.
_in_progress: list[_RunLevel] = []


def verbosity_level() -> int:
    """
    How verbose the run in progress is: 0 (not asked for, no verbosity, or no run) to 3 (`-vvv`).

    For what `echo` doesn't do, such as writing more to a file of your own at `-vv`:
    `if verbosity_level() >= 2: report.write(...)`.

    It belongs to the run: runs in threads at the same time each have their own, and a run inside a run gives it back
    as it found it. In a thread the command started itself it is the run's too, unless several runs are in progress
    (the thread can't tell which is its own, and reads 0: start it with `contextvars.copy_context().run`).

    Returns:
        int: The level the user typed: `-v` 1, `-vv` 2, `-vvv` 3, `--verbose` 1.
    """
    current = _run_level.get()
    if current is not None:
        return current.level
    running = tuple(_in_progress)                       # read once: another thread's run may end meanwhile
    return running[0].level if len(running) == 1 else 0


def set_verbosity(new: int) -> _RunLevel | None:
    """Start a run's level, and give the run's it replaces, for `restore_verbosity`."""
    previous = _run_level.get()
    started = _RunLevel(new)
    _in_progress.append(started)
    _run_level.set(started)
    return previous


def change_verbosity(new: int) -> None:
    """Change the level of the run in progress, once its command line is read."""
    current = _run_level.get()
    assert current is not None, "a run has started its level"
    current.level = new
    return


def restore_verbosity(previous: _RunLevel | None) -> None:
    """End a run's level and put back what it replaced: a run that ends never leaves its own for the next."""
    ended = _run_level.get()
    if ended is not None:
        _in_progress.remove(ended)
    _run_level.set(previous)
    return


_KEPT_FOR: Final = "which kremy keeps for verbosity (Main(..., verbosity = True))"


def _verbosity_clash(entry: Entry) -> str | None:
    """What is wrong with an entry that takes `--verbose` or `-v`: a module's function, so an app can be pickled."""
    if entry.form == "--verbose" or entry.name in ("v", "verbose"):
        return f"{entry.name} would be typed --verbose or -v, {_KEPT_FOR}. Rename it, or leave verbosity off"
    if entry.short == "v" or entry.form == "-v":
        return f"{entry.name} takes the short name -v, {_KEPT_FOR}. Give it another short name, or leave verbosity off"
    return None


def kept_verbosity() -> "KeptFlag":
    """What an app with `Main(..., verbosity = True)` keeps for kremy: `-v` to `-vvv`, `--verbose`, and a command's name."""
    from .kept import KeptFlag                          # only for an app with verbosity

    return KeptFlag(
        clash = _verbosity_clash,
        flag = Flag(
            name = "verbose",
            form = "--verbose",
            annotation = int,
            kind = "count",
            default = 0,
            declared_by = "kremy",
            doc = "Print more: -v, -vv, -vvv or --verbose, each one more.",
            short = "v",
            ),
        command_clash = f"named verbose clashes with --verbose, {_KEPT_FOR}. Rename it, or leave verbosity off",
        )
