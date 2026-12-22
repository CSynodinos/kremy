"""
What each of kremy's flags keeps to itself in an app (`KeptFlag`): the check that no name of the app's is one, and the
flag added to what the scanner and the help read, taken off again for the command about to be bound.
"""
from .._spec import AppSpec, CommandSpec, Flag, GroupSpec, KremyDefinitionError, LayerSpec, Positional, every_command
from collections.abc import Callable, Iterable
from dataclasses import replace
from typing import NamedTuple, cast


__all__ = ["KeptFlag", "check_entries_free", "check_node_free", "with_kept_flags", "without_kept_flags"]


class KeptFlag(NamedTuple):
    """
    One of kremy's flags.

    Args:
        clash (Callable[[Flag | Positional], str | None]): What is wrong with a flag or a positional that takes a name of
            the flag's, with the fix; `None` when it takes none.
        flag (Flag | None): The flag, as it is added to an app; `None` for `--version`, read before the line is.
        command_clash (str): What is wrong with a command or a group of the flag's name, with the fix; empty when it is free.
    """
    clash: Callable[[Flag | Positional], str | None]
    flag: Flag | None = None
    command_clash: str = ""


def check_entries_free(kept: KeptFlag, entries: Iterable[Flag | Positional], owner: str) -> None:
    """
    Refuse a flag or a positional that takes a name of one of kremy's flags; `owner` names a positional's.

    Raises:
        KremyDefinitionError: Naming it, with the fix.
    """
    for entry in entries:
        if (clash := kept.clash(entry)) is not None:
            raise KremyDefinitionError(f"{entry.owner if isinstance(entry, Flag) and entry.owner else owner}: {clash}")
    return


def check_node_free(kept: KeptFlag, node: CommandSpec | GroupSpec) -> None:
    """
    `check_entries_free` for a command, or for all a group holds, their own names checked too.

    Raises:
        KremyDefinitionError: Naming it, with the fix.
    """
    for inner in (*_every_group(node), *every_command({"": node})):
        owner = inner.layers[-1].cls.__name__           # the class that declares it: a group's command by the group
        if kept.command_clash and kept.flag is not None and inner.command_sequence[-1] == kept.flag.name:
            raise KremyDefinitionError(
                f"{owner}: a {'group' if isinstance(inner, GroupSpec) else 'command'} {kept.command_clash}"
                )
        if isinstance(inner, CommandSpec):
            check_entries_free(kept, (*inner.flags, *inner.positionals), f"{owner}.{inner.target.__name__}")
    return


def _every_group(node: CommandSpec | GroupSpec) -> list[GroupSpec]:
    """The group and every group under it; none for a command."""
    if isinstance(node, CommandSpec):
        return []
    return [node, *(group for inner in node.commands.values() for group in _every_group(inner))]


def with_kept_flags(root: AppSpec | CommandSpec, kept: Iterable[KeptFlag]) -> AppSpec | CommandSpec:
    """
    The app with kremy's flags: a function's own, or a class app's global ones, on every line and in the app's layer (so
    the help lists them under `Global flags`).
    """
    for one in kept:
        if one.flag is not None:
            of_class = root.target if isinstance(root, AppSpec) else None
            root = cast(AppSpec | CommandSpec, _with_flag(root, replace(one.flag, of_class = of_class)))
    return root


def _with_flag(node: AppSpec | GroupSpec | CommandSpec, flag: Flag) -> AppSpec | GroupSpec | CommandSpec:
    layers = _in_app_layer(node.layers, lambda flags: (*flags, flag))
    if isinstance(node, CommandSpec):
        return replace(node, flags = (*node.flags, flag), layers = layers)
    commands = {key: cast(CommandSpec | GroupSpec, _with_flag(inner, flag)) for key, inner in node.commands.items()}
    return replace(node, flags = (*node.flags, flag), layers = layers, commands = commands)


def without_kept_flags(command: CommandSpec, kept: Iterable[KeptFlag]) -> CommandSpec:
    """The command as the app declares it: what it is bound and called with, so none takes kremy's flags."""
    names = {one.flag.name for one in kept if one.flag is not None}     # no flag of the app has one: `check_node_free`
    if not names:
        return command

    def the_apps(flags: tuple[Flag, ...]) -> tuple[Flag, ...]:
        return tuple(flag for flag in flags if flag.name not in names)

    return replace(command, flags = the_apps(command.flags), layers = _in_app_layer(command.layers, the_apps))


def _in_app_layer(
    layers: tuple[LayerSpec, ...],
    change: Callable[[tuple[Flag, ...]], tuple[Flag, ...]],
    ) -> tuple[LayerSpec, ...]:
    """The layers with the app's flags (the first's) changed; a function app has none."""
    return tuple(replace(layer, flags = change(layer.flags)) if layer is layers[0] else layer for layer in layers)
