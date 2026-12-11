"""
A group's or a command class's spec, from what `Main`'s list or an entry point gave: the class resolved (a factory
called once), its name as typed, its commands (each with the flags of the classes along its path).
"""
from .members import collect_cls_members, refuse_command_attributes
from .flag_fields import class_layer
from .._classes import BaseApp, Command, CommandGroup, class_name_keyword, own_doc
from .._spec import (
    CommandSpec,
    GroupSpec,
    KremyDefinitionError,
    LayerSpec,
    arg_docs_from_docstring,
    hide_and_hide_flags_conflict_check,
    command_key,
    describe_object,
    function_label,
    get_method_spec,
    hidden_flag_names,
    is_hidden,
    with_hidden_flags,
    )
from collections.abc import Callable
from dataclasses import replace
from types import FunctionType
from typing import Any, cast
import inspect
import re


__all__ = [
    "add_command_once",
    "NestedBuilder",
    "build_group_spec",
    "class_command_name",
    "command_class",
    "CommandClass",
    "GroupClass",
    "method_command",
    "resolve_item_type",
    ]


#* A group's class, a command class: what `Main`'s list and the plugins give, once resolved.
type GroupClass = type[CommandGroup[Any, Any]]
type CommandClass = type[Command[Any, Any]]
#* What builds the groups and command classes a group lists, given the group's layers and the names its methods took.
type NestedBuilder = Callable[[tuple[LayerSpec, ...], dict[str, str]], dict[str, CommandSpec | GroupSpec]]


def resolve_item_type(item: object, place: str) -> GroupClass | CommandClass:
    """
    A group or command class from an item of `Main`'s list or an entry point: a class as it is (a class is callable
    too, so this is asked first), anything else callable called once, with no arguments.

    Args:
        item (object): What was given.
        place (str): How a message names where it was given (`Main's list, item 2`, `plugin "cache" (mycli_cache)`).

    Raises:
        KremyDefinitionError: Not a group or command class, a factory that raised, or one that returned anything else.
    """
    if not callable(item):
        raise KremyDefinitionError(
            f"{place} is {describe_object(item)}: give a CommandGroup or Command class, or a function that returns one"
            )
    if isinstance(item, type):
        if issubclass(item, (CommandGroup, Command)):
            return cast("GroupClass | CommandClass", item)
        if issubclass(item, BaseApp):
            raise KremyDefinitionError(
                f"{place}: {item.__name__} is a BaseApp, and the app is Main's first argument. The list takes groups "
                "and Command classes"
                )
        raise KremyDefinitionError(f"{place}: the class {item.__name__} is neither a CommandGroup nor a Command")
    label = function_label(item)
    try:
        made = item()
    except Exception as error:
        raise KremyDefinitionError(f"{place}: {label}() raised {type(error).__name__}: {error}") from error
    if _is_group_or_command_class(made):
        return cast("GroupClass | CommandClass", made)
    raise KremyDefinitionError(
        f"{place}: {label}() returned {describe_object(made)}, which is neither a CommandGroup nor a Command class"
        )


def _is_group_or_command_class(obj: object) -> bool:
    """Whether an object is a `CommandGroup` or a `Command` class."""
    return isinstance(obj, type) and issubclass(obj, (CommandGroup, Command))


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
    A group: its flags, its methods as commands (each with the flags of every class along its path), the groups and
    command classes it lists (`commands = [...]`, built by `nested`), its private names.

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
            f"{cls.__name__} has no commands: a group holds at least one (a public method, or a class in "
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


def command_class(cls: CommandClass, path: tuple[str, ...], above: tuple[LayerSpec, ...]) -> CommandSpec:
    """
    A command class: run by its `__call__`, whose signature is its inputs, read as a function's; its doc its class's
    docstring, whose `Args:` describe `__call__`'s parameters. It holds no flags: its attributes are private state.

    Raises:
        KremyDefinitionError: As its members are refused; a public attribute (its own or a mixin's); a docstring on
            `__call__`; an `Args:` entry naming no parameter of `__call__`.
    """
    refuse_command_attributes(cls)
    layer = class_layer(cls)
    collect_cls_members(cls, "command")
    call = vars(cls).get("__call__") or next(vars(k)["__call__"] for k in cls.__mro__ if "__call__" in vars(k))
    if not isinstance(call, FunctionType):
        raise KremyDefinitionError(
            f"{cls.__name__}.__call__ is no plain method, and a Command is run by it: def __call__(self, ...)"
            )
    if inspect.unwrap(call).__doc__:
        raise KremyDefinitionError(
            f"{cls.__name__}.__call__ has a docstring, and a Command's doc is its class's: move it there (its Args: "
            "describe __call__'s parameters)"
            )
    if is_hidden(call):
        raise KremyDefinitionError(
            f"{cls.__name__}.__call__ is marked @hide, and a Command is hidden as a whole: put @hide on class "
            f"{cls.__name__}"
            )
    hide_and_hide_flags_conflict_check(cls, cls.__name__, flags_of = call)
    spec = get_method_spec(call, command_sequence = path)
    doc = own_doc(cls)
    docs = arg_docs_from_docstring(doc)
    parameters = list(inspect.signature(call).parameters)[1:]
    unknown = [entry for entry in docs if entry not in parameters]
    if unknown:
        raise KremyDefinitionError(
            f"{cls.__name__}: its docstring's Args: names {unknown[0]}, and __call__ has no such parameter. Fix the "
            "name, or remove the entry"
            )
    spec = replace(
        spec,
        positionals = tuple(replace(entry, doc = docs.get(entry.name, "")) for entry in spec.positionals),
        flags = with_hidden_flags(
            tuple(replace(entry, doc = docs.get(entry.name, "")) for entry in spec.flags),
            spec.positionals,
            hidden_flag_names(cls),
            label = cls.__name__,
            ),
        doc = doc,
        hidden = is_hidden(cls),
        )
    return _along_path(spec, (*above, layer))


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


def class_command_name(cls: GroupClass | CommandClass) -> str:
    """
    A group's or command class's name: its `name = ...`, else its class name in lower case (`DeployAll` is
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
            f"{holder.__name__}: the command {name} is both {owners[name]} and {what}. Rename one of them (a group or "
            "a Command class takes name = ...)"
            )
    owners[name] = what
    return
