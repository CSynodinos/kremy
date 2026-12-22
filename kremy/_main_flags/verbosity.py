"""
Verbosity: the level of a run (`-v`, `-vv`, `-vvv`), and the flag `Main(..., verbosity = True)` gives an app.

The level is a context variable, set when a run has read its command line and put back when the run ends, so anything
printing a verbose message (`echo`) reads it without knowing the app. A thread the command starts has no context of the
run: it is given the level of the only run in progress, as its lines are given to the only log open. The flag is kremy's: added to the specs
the scanner and the help read, never to those a command is bound with, so no command takes it as a parameter.
"""
from .._spec import (
    AppSpec,
    CommandSpec,
    Flag,
    GroupSpec,
    KremyDefinitionError,
    Positional,
    every_command,
    function_label,
    )
from contextvars import ContextVar
from typing import Final

__all__ = ["MOST_VERBOSE", "verbosity_level", "change_level", "restore", "set_level", "with_verbosity_flag",
    "check_verbosity_free", "check_node_verbosity_free",
    "check_flags_verbosity_free"]


#* How far verbosity goes: -vvv.
MOST_VERBOSE: Final = 3

_FLAG_DOC: Final = "Print more: -v, -vv, -vvv or --verbose, each one more."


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


def set_level(new: int) -> _RunLevel | None:
    """Start a run's level, and give the run's it replaces, for `restore`."""
    previous = _run_level.get()
    started = _RunLevel(new)
    _in_progress.append(started)
    _run_level.set(started)
    return previous


def change_level(new: int) -> None:
    """Change the level of the run in progress, once its command line is read."""
    current = _run_level.get()
    assert current is not None, "a run has started its level"
    current.level = new
    return


def restore(previous: _RunLevel | None) -> None:
    """End a run's level and put back what it replaced: a run that ends never leaves its own for the next."""
    ended = _run_level.get()
    if ended is not None:
        _in_progress.remove(ended)
    _run_level.set(previous)
    return


def _verbose_flag(of_class: type | None) -> Flag:
    return Flag(
        name = "verbose",
        form = "--verbose",
        annotation = int,
        kind = "count",
        default = 0,
        declared_by = "kremy",
        doc = _FLAG_DOC,
        layer_class = of_class,
        short = "v",
        )


def with_verbosity_flag(spec: CommandSpec | AppSpec) -> CommandSpec | AppSpec:
    """
    The spec with kremy's verbosity flag among its flags: a function app's own, a class app's global (so the app's
    help lists it with the global flags, and every command's line reads it).
    """
    from .added import with_kremy_flag                  # only for an app with verbosity

    return with_kremy_flag(spec, _verbose_flag)


def check_verbosity_free(spec: CommandSpec | AppSpec) -> None:
    """
    Refuse what would clash with kremy's verbosity flag: a command or a group named `verbose`, and a flag or a
    positional that would be typed `--verbose` or `-v` (or is named `v` or `verbose`), at any level of the app.

    Raises:
        KremyDefinitionError: Naming it, with the fix.
    """
    if isinstance(spec, CommandSpec):
        _check_entries(spec.flags, spec.positionals, function_label(spec.target))
        return
    check_flags_verbosity_free(spec.flags, spec.target.__name__)
    for name, node in spec.children.items():
        if name not in spec.plugins:                    # a plugin's were checked when it was added
            check_node_verbosity_free(name, node)
    return


def check_flags_verbosity_free(flags: tuple[Flag, ...], owner: str) -> None:
    """
    `check_verbosity_free` for one class's flags (the app's, checked before any plugin is added).

    Raises:
        KremyDefinitionError: Naming it, with the fix.
    """
    _check_entries(flags, (), owner)
    return


def check_node_verbosity_free(name: str, node: CommandSpec | GroupSpec) -> None:
    """
    `check_verbosity_free` for one command or group of a class app, by its name: what a plugin must pass on its own.

    Raises:
        KremyDefinitionError: Naming it, with the fix.
    """
    _check_group_names(name, node)
    for command in (every_command(node.children) if isinstance(node, GroupSpec) else (node,)):
        #* Named by the class that declares it: a group's command by the group.
        owner = command.layers[-1].cls.__name__
        if command.path[-1:] == ("verbose",):
            raise KremyDefinitionError(
                f"{owner}: a command named verbose clashes with --verbose, which kremy keeps for verbosity "
                "(Main(..., verbosity = True)). Rename it, or leave verbosity off"
                )
        _check_entries(command.flags, command.positionals, f"{owner}.{command.target.__name__}")
    return


def _check_group_names(name: str, node: CommandSpec | GroupSpec) -> None:
    """
    Refuse a group named `verbose`, at any depth.

    Raises:
        KremyDefinitionError: Naming it, with the fix.
    """
    if not isinstance(node, GroupSpec):
        return
    if name == "verbose":
        raise KremyDefinitionError(
            f"{node.layers[-1].cls.__name__}: a group named verbose clashes with --verbose, which kremy keeps for "
            "verbosity (Main(..., verbosity = True)). Rename it, or leave verbosity off"
            )
    for key, inner in node.children.items():
        _check_group_names(key, inner)
    return


def _check_entries(flags: tuple[Flag, ...], positionals: tuple[Positional, ...], owner: str) -> None:
    for entry in (*flags, *positionals):
        shown = entry.declared_by if isinstance(entry, Flag) and entry.declared_by else owner
        short = entry.short
        if entry.form == "--verbose" or entry.name in ("v", "verbose"):
            raise KremyDefinitionError(
                f"{shown}: {entry.name} would be typed --verbose or -v, which kremy keeps for verbosity "
                "(Main(..., verbosity = True)). Rename it, or leave verbosity off"
                )
        if short == "v" or entry.form == "-v":
            raise KremyDefinitionError(
                f"{shown}: {entry.name} takes the short name -v, which kremy keeps for verbosity "
                "(Main(..., verbosity = True)). Give it another short name, or leave verbosity off"
                )
    return
