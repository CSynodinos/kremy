"""
Verbosity: the level of a run (`-v`, `-vv`, `-vvv`), and the flag `Main(..., verbosity = True)` gives an app.

The level is a context variable (so each thread, and each asyncio task, has its own), set when a run has read its command line and put back when the run ends, so
anything printing a verbose message (`echo`) reads it without knowing the app. The flag is kremy's: added to the specs
the scanner and the help read, never to those a command is bound with, so no command takes it as a parameter.
"""
from .._spec import (
    AppSpec,
    CommandSpec,
    Flag,
    GroupSpec,
    KremyDefinitionError,
    LayerSpec,
    Positional,
    every_command,
    function_label,
    )
from contextvars import ContextVar
from dataclasses import replace
from typing import Final

__all__ = ["MOST_VERBOSE", "verbosity_level", "restore", "set_level", "with_verbosity_flag",
    "check_verbosity_free", "check_node_verbosity_free",
    "check_flags_verbosity_free"]


#* How far verbosity goes: -vvv.
MOST_VERBOSE: Final = 3

_FLAG_DOC: Final = "Print more: -v, -vv, -vvv or --verbose, each one more."

_level: ContextVar[int] = ContextVar("kremy_verbosity_level", default = 0)


def verbosity_level() -> int:
    """
    How verbose the run in progress is: 0 (not asked for, no verbosity, or no run) to 3 (`-vvv`).

    For what `echo` doesn't do, such as writing more to a file of your own at `-vv`:
    `if verbosity_level() >= 2: report.write(...)`.

    It belongs to the thread (or asyncio task) that runs the app: runs in threads at the same time each have their
    own, and a run inside a run gives it back as it found it.

    Returns:
        int: The level the user typed: `-v` 1, `-vv` 2, `-vvv` 3, `--verbose` 1.
    """
    return _level.get()


def set_level(new: int) -> int:
    """Set the level of the run in progress, and give the one it replaces, for `restore`."""
    previous = _level.get()
    _level.set(new)
    return previous


def restore(previous: int) -> None:
    """Put back the level `set_level` replaced: a run that ends never leaves its own for the next."""
    _level.set(previous)


def _verbose_flag(of_class: type | None) -> Flag:
    return Flag(
        name = "verbose",
        form = "--verbose",
        annotation = int,
        kind = "count",
        default = 0,
        owner = "kremy",
        doc = _FLAG_DOC,
        of_class = of_class,
        short = "v",
        )


def with_verbosity_flag(spec: CommandSpec | AppSpec) -> CommandSpec | AppSpec:
    """
    The spec with kremy's verbosity flag among its flags: a function app's own, a class app's global (so the app's
    help lists it with the global flags, and every command's line reads it).
    """
    if isinstance(spec, CommandSpec):
        return replace(spec, flags = (*spec.flags, _verbose_flag(None)))
    app_class = spec.target
    flag = _verbose_flag(app_class)

    def with_flag(node: CommandSpec | GroupSpec) -> CommandSpec | GroupSpec:
        if isinstance(node, GroupSpec):
            return replace(
                node,
                flags = (*node.flags, flag),
                commands = {key: with_flag(found) for key, found in node.commands.items()},
                layers = _in_app_layer(node.layers, flag),
                )
        return replace(node, flags = (*node.flags, flag), layers = _in_app_layer(node.layers, flag))

    commands = {name: with_flag(node) for name, node in spec.commands.items()}
    return replace(spec, flags = (*spec.flags, flag), commands = commands, layers = _in_app_layer(spec.layers, flag))


def _in_app_layer(layers: tuple[LayerSpec, ...], flag: Flag) -> tuple[LayerSpec, ...]:
    """The layers with the app's (the first) holding the flag, for the help's `Global flags`."""
    if not layers:
        return layers
    first = layers[0]
    return (replace(first, flags = (*first.flags, flag)), *layers[1:])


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
    for name, node in spec.commands.items():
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
    for command in (every_command(node.commands) if isinstance(node, GroupSpec) else (node,)):
        #* Named by the class that declares it: a group's command by the group, a Command class by itself.
        owner = command.layers[-1].cls.__name__
        if command.command_sequence[-1:] == ("verbose",):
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
    for key, inner in node.commands.items():
        _check_group_names(key, inner)
    return


def _check_entries(flags: tuple[Flag, ...], positionals: tuple[Positional, ...], owner: str) -> None:
    for entry in (*flags, *positionals):
        shown = entry.owner if isinstance(entry, Flag) and entry.owner else owner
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
