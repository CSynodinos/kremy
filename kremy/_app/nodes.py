"""
A group's spec, from what `Main`'s list or an entry point gave: the class resolved (a factory called once), its name as
typed, its commands (each with the flags of the classes along its path).
"""
from .members import collect_cls_members
from .flag_fields import class_layer
from .._classes import BaseApp, CommandGroup, class_name_keyword, own_doc
from .._spec import (
    CommandSpec,
    GroupSpec,
    KremyDefinitionError,
    LayerSpec,
    command_key,
    describe_object,
    function_label,
    get_method_spec,
    is_hidden,
    )
from collections.abc import Callable
from dataclasses import replace
from types import FunctionType
from typing import Any, cast
import re


__all__ = [
    "add_command_once",
    "NestedBuilder",
    "build_group_spec",
    "class_command_name",
    "GroupClass",
    "method_command",
    "resolve_item_type",
    ]


#* A group's class: what `Main`'s list and the plugins give, once resolved.
type GroupClass = type[CommandGroup[Any, Any]]
#* What builds the groups a group lists, given the group's layers and the names its methods took.
type NestedBuilder = Callable[[tuple[LayerSpec, ...], dict[str, str]], dict[str, CommandSpec | GroupSpec]]


def resolve_item_type(item: object, place: str) -> GroupClass:
    """
    A group from an item of `Main`'s list or an entry point: a class as it is (a class is callable
    too, so this is asked first), anything else callable called once, with no arguments.

    Args:
        item (object): What was given.
        place (str): How a message names where it was given (`Main's list, item 2`, `plugin "cache" (mycli_cache)`).

    Raises:
        KremyDefinitionError: Not a group, a factory that raised, or one that returned anything else.
    """
    if not callable(item):
        raise KremyDefinitionError(
            f"{place} is {describe_object(item)}: give a CommandGroup, or a function that returns one"
            )
    if isinstance(item, type):
        if issubclass(item, CommandGroup):
            return cast("GroupClass", item)
        if issubclass(item, BaseApp):
            raise KremyDefinitionError(
                f"{place}: {item.__name__} is a BaseApp, and an app is Main's first argument, never a group: "
                f"Main({item.__name__}), or remove it from here"
                )
        raise KremyDefinitionError(
            f"{place}: the class {item.__name__} is no CommandGroup: derive it from one (class "
            f"{item.__name__}(CommandGroup)), or remove it from here"
            )
    label = function_label(item)
    try:
        made = item()
    except Exception as error:
        raise KremyDefinitionError(f"{place}: {label}() raised {type(error).__name__}: {error}") from error
    if _is_group(made):
        return cast("GroupClass", made)
    raise KremyDefinitionError(
        f"{place}: {label}() returned {describe_object(made)}, which is no CommandGroup: return a CommandGroup class"
        )


def _is_group(obj: object) -> bool:
    """Whether an object is a `CommandGroup` class."""
    return isinstance(obj, type) and issubclass(obj, CommandGroup)


def method_command(method: FunctionType, path: tuple[str, ...], layers: tuple[LayerSpec, ...]) -> CommandSpec:
    """A method's command: its own spec, then the flags of every class along its path."""
    return _along_path(get_method_spec(method, command_sequence = path), layers)


def _along_path(spec: CommandSpec, layers: tuple[LayerSpec, ...]) -> CommandSpec:
    """A command's spec with its path's classes: their flags after its own, the innermost first."""
    path_flags = tuple(flag for layer in reversed(layers) for flag in layer.flags)
    return replace(spec, flags = (*spec.flags, *path_flags), layers = layers)


def build_group_spec(
    cls: GroupClass,
    path: tuple[str, ...],
    above: tuple[LayerSpec, ...],
    distribution: str,
    nested: NestedBuilder,
    ) -> GroupSpec:
    """
    A group: its flags, its methods as commands (each with the flags of every class along its path), the groups it
    lists (`commands = [...]`, built by `nested`), its private names.

    Args:
        cls (GroupClass): The group.
        path (tuple[str, ...]): The words that reach it (`("deploy", "canary")`).
        above (tuple[LayerSpec, ...]): The layers above it: the app's, then each group's.
        distribution (str): For a plugin, its distribution; empty otherwise.
        nested (NestedBuilder): Builds what the group lists, given its layers and the names its methods took.

    Raises:
        KremyDefinitionError: As its members and flags are refused; a group with no commands; two of its commands
            one name; every command hidden.
    """
    layer = class_layer(cls)
    methods, private = collect_cls_members(cls, "group")
    layers = (*above, layer)
    commands: dict[str, CommandSpec | GroupSpec] = {}
    owners: dict[str, str] = {}
    for method_name, method in methods:
        key = command_key(method_name)
        add_command_once(cls, owners, key, f"{cls.__name__}.{method_name}")
        commands[key] = method_command(method, (*path, key), layers)
    commands.update(nested(layers, owners))
    if not commands:
        raise KremyDefinitionError(
            f"{cls.__name__} has no commands: a group holds at least one (a public method, or a group in "
            "commands = [...])"
            )
    if all(command.hidden for command in commands.values()):
        #* Even a hidden group lists its commands in the help the user asks of it.
        hide_group = "" if is_hidden(cls) else f", or hide the group (@hide on class {cls.__name__})"
        raise KremyDefinitionError(
            f"Every command of {cls.__name__} is hidden, so the group would list none: remove @hide from one of "
            f"them{hide_group}"
            )
    return GroupSpec(
        command_sequence = path,
        target = cls,
        # The flags of this group: its own, then those of the layers above it.
        flags = (*layer.flags, *(flag for above_layer in reversed(above) for flag in above_layer.flags)),
        commands = commands,
        private = private,
        doc = own_doc(cls),
        layers = layers,
        plugin = distribution,
        hidden = is_hidden(cls),
        )


def _checked_name(cls: type, given: object) -> str | None:
    """
    A class's `name = ...` as given: text, or `None` for none.

    Raises:
        KremyDefinitionError: Anything else, naming what it was and the fix.
    """
    if given is None or isinstance(given, str):
        return given
    raise KremyDefinitionError(
        f'{cls.__name__}: name = {describe_object(given)} must be the command as typed, in text: name = "make"'
        )


def class_command_name(cls: GroupClass) -> str:
    """
    A group's name: its `name = ...`, else its class name in lower case (`DeployAll` is
    `deployall`), read by the flags' rules (`command_key`).

    Raises:
        KremyDefinitionError: A name that isn't text, or isn't one word of letters, digits, `-` and `_`, starting with
            a letter or a digit; a name with `__`.
    """
    given = _checked_name(cls, class_name_keyword(cls))
    name = given if given is not None else cls.__name__.lower()
    shown = f'name = "{given}"' if given is not None else f"its name {cls.__name__}"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name):
        raise KremyDefinitionError(
            f"{cls.__name__}: {shown} can't be typed as one command: use letters, digits, - and _, starting with a "
            "letter or a digit"
            )
    if "__" in name:
        raise KremyDefinitionError(f"{cls.__name__}: {shown} has a double underscore. Use one")
    return command_key(name)


def add_command_once(holder: type, owners: dict[str, str], name: str, what: str) -> None:
    """
    Take a command name in a set (the app's, or a group's), refusing one already taken.

    Args:
        holder (type): The app or the group, for the message.
        owners (dict[str, str]): The names taken so far, with what holds each.
        name (str): The name.
        what (str): What it names (`App.deploy`, `the group Deploy`, `plugin "cache" (mycli_cache)`).
    """
    if name in owners:
        raise KremyDefinitionError(
            f"{holder.__name__}: the command {name} is both {owners[name]} and {what}. Rename one of them (a group takes "
            "name = ...)"
            )
    owners[name] = what
    return
