"""
A group's or a plugin command's spec, from what a `groups = [...]` or an entry point gave: the class resolved (a factory
called once), its name as typed, its commands (each with the flags of the classes along its path).
"""
from .members import collect_cls_members, refuse_command_attributes
from .flag_fields import build_layer_spec
from .._classes import BaseApp, CommandGroup, PluginCommand, PluginGroup, class_name_keyword, own_doc
from .._spec import (
    CommandSpec,
    Flag,
    KremyDefinitionError,
    LayerSpec,
    build_method_spec,
    command_key,
    describe_object,
    function_label,
    )
from .._spec.docstrings import arg_docs_from_docstring
from .._spec.hiding import hidden_flag_names, is_hidden, refuse_hide_with_hide_flags, with_hidden_flags
from dataclasses import replace
from types import FunctionType
from typing import Any, cast
import inspect
import re


__all__ = [
    "take_command_name",
    "class_command_name",
    "flags_along",
    "GroupClass",
    "method_command",
    "plugin_command",
    "PluginClass",
    "resolve_item_type",
    "resolve_plugin_type",
    ]


#* A group's class: what a `groups = [...]` gives, once resolved.
type GroupClass = type[CommandGroup[Any, Any]]
#* What an entry point gives, once resolved: a group or a single command from another package.
type PluginClass = type[PluginGroup[Any]] | type[PluginCommand[Any]]


def resolve_item_type(item: object, place: str) -> GroupClass:
    """
    A group from an item of a `groups = [...]`: a class as it is (a class is callable too, so this is asked first),
    anything else callable called once, with no arguments.

    Args:
        item (object): What was given.
        place (str): How a message names where it was given (`Shop's groups, item 2`).

    Raises:
        KremyDefinitionError: Not a group (a plugin among them: it comes from an entry point), a factory that raised,
            or one that returned anything else.
    """
    made, label = _call_factory(item, place, "a CommandGroup", raised = Exception)
    if _is_class_of(made, PluginGroup, PluginCommand):
        kind = "PluginGroup" if _is_class_of(made, PluginGroup) else "PluginCommand"
        raise KremyDefinitionError(
            f"{place}: {getattr(made, '__name__')} is a {kind}, which an app gets from its package's entry point, never from "
            "groups = [...]: remove it from here, or make it a CommandGroup"
            )
    if _is_class_of(made, CommandGroup):
        return cast("GroupClass", made)
    raise _wrong_class_refusal(made, label, place, wanted = "CommandGroup")


def resolve_plugin_type(item: object, place: str) -> PluginClass:
    """
    A plugin from what an entry point loaded: a `PluginGroup` or `PluginCommand` class as it is, anything else callable
    called once, with no arguments (a factory), which must return one.

    Args:
        item (object): What was loaded.
        place (str): How a message names it (`plugin "cache" (mycli_cache)`).

    Raises:
        KremyDefinitionError: Not a plugin class (a plain `CommandGroup` among them), a factory that raised, or one
            that returned anything else.
    """
    made, label = _call_factory(item, place, "a PluginGroup or PluginCommand class", raised = (Exception, SystemExit))
    if _is_class_of(made, PluginGroup, PluginCommand):
        return cast("PluginClass", made)
    if _is_class_of(made, CommandGroup):
        name = getattr(made, "__name__")
        raise KremyDefinitionError(
            f"{place}: {name} is a CommandGroup, and a plugin is a PluginGroup or a PluginCommand: derive it from "
            f"PluginGroup (class {name}(PluginGroup))"
            )
    raise _wrong_class_refusal(made, label, place, wanted = "PluginGroup or PluginCommand")


def _is_class_of(made: object, *kinds: type) -> bool:
    """Whether something is a class derived from one of these."""
    return isinstance(made, type) and issubclass(made, kinds)


def _call_factory(
    item: object,
    place: str,
    wanted: str,
    raised: type[BaseException] | tuple[type[BaseException], ...],
    ) -> tuple[object, str | None]:
    """
    What an item stands for: a class as it is, with no factory; anything else callable called once, with its label.

    Args:
        item (object): What was given.
        place (str): How a message names where it was given.
        wanted (str): What it should be, as a message says it.
        raised (type[BaseException] | tuple[type[BaseException], ...]): What a factory may raise and be refused for: a
            plugin's `sys.exit` too, which must not end the app.

    Raises:
        KremyDefinitionError: Nothing callable, or a factory that raised.
    """
    if not callable(item):
        raise KremyDefinitionError(f"{place} is {describe_object(item)}: give {wanted}, or a function that returns one")
    if isinstance(item, type):
        return item, None
    label = function_label(item)
    try:
        return item(), label
    except raised as error:
        raise KremyDefinitionError(f"{place}: {label}() raised {type(error).__name__}: {error}") from error


def _wrong_class_refusal(made: object, label: str | None, place: str, *, wanted: str) -> KremyDefinitionError:
    """The refusal of what is no `wanted` class: an app, another class, or what a factory returned."""
    if label is not None:
        return KremyDefinitionError(
            f"{place}: {label}() returned {describe_object(made)}, which is no {wanted}: return a {wanted} class"
            )
    assert isinstance(made, type)
    name = made.__name__
    if issubclass(made, BaseApp):
        return KremyDefinitionError(
            f"{place}: {name} is a BaseApp, and an app is what Main is given, never a group: Main({name}), or remove "
            "it from here"
            )
    first = wanted.split(" or ")[0]
    return KremyDefinitionError(
        f"{place}: the class {name} is no {wanted}: derive it from one (class {name}({first})), or remove it from here"
        )


def method_command(
    method: FunctionType,
    path: tuple[str, ...],
    layers: tuple[LayerSpec, ...],
    *,
    static: bool = False,
    ) -> CommandSpec:
    """A method's command (a staticmethod's, called without the object): its own spec, then the flags along its path."""
    return _along_path(build_method_spec(method, path = path, static = static), layers)


def _along_path(spec: CommandSpec, layers: tuple[LayerSpec, ...]) -> CommandSpec:
    """A command's spec with its path's classes: their flags after its own, the innermost first."""
    return replace(spec, flags = (*spec.flags, *flags_along(layers)), layers = layers)


def flags_along(layers: tuple[LayerSpec, ...]) -> tuple[Flag, ...]:
    """The flags of the classes along a path, the innermost class's first."""
    return tuple(flag for layer in reversed(layers) for flag in layer.flags)


def plugin_command(cls: type[PluginCommand[Any]], path: tuple[str, ...], above: tuple[LayerSpec, ...]) -> CommandSpec:
    """
    A plugin command: run by its `__call__`, whose signature is its inputs, read as a function's; its doc its class's
    docstring, whose `Args:` describe `__call__`'s parameters. It holds no flags: its attributes are private state.

    Raises:
        KremyDefinitionError: As its members and its `__call__` are refused; a public attribute (its own or a mixin's);
            an `Args:` entry naming no parameter of `__call__`.
    """
    refuse_command_attributes(cls)
    layer = build_layer_spec(cls)
    collect_cls_members(cls, "command")
    name = cls.__name__
    call = _run_method(cls)
    refuse_hide_with_hide_flags(cls, name, flags_of = call)
    spec = build_method_spec(call, path = path)
    doc = own_doc(cls)
    docs = arg_docs_from_docstring(doc)
    parameters = list(inspect.signature(call).parameters)[1:]
    unknown = [arg_name for arg_name in docs if arg_name not in parameters]
    if unknown:
        raise KremyDefinitionError(
            f"{name}: its docstring's Args: names {unknown[0]}, and __call__ has no such parameter. Fix the name, or "
            "remove the entry"
            )
    positionals = tuple(replace(positional, doc = docs.get(positional.name, "")) for positional in spec.positionals)
    flags = tuple(replace(flag, doc = docs.get(flag.name, "")) for flag in spec.flags)
    spec = replace(
        spec,
        positionals = positionals,
        flags = with_hidden_flags(flags, positionals, hidden_flag_names(cls), label = name),
        doc = doc,
        hidden = is_hidden(cls),
        )
    return _along_path(spec, (*above, layer))


def _run_method(cls: type[PluginCommand[Any]]) -> FunctionType:
    """
    The `__call__` a plugin command is run by.

    Raises:
        KremyDefinitionError: No plain method; a docstring on it; marked `@hide`; a `__post_init__` beside it (its own
            or a mixin's).
    """
    name = cls.__name__
    call = next(vars(klass)["__call__"] for klass in cls.__mro__ if "__call__" in vars(klass))
    if not isinstance(call, FunctionType):
        raise KremyDefinitionError(
            f"{name}.__call__ is no plain method, and a PluginCommand is run by it: def __call__(self, ...)"
            )
    if inspect.unwrap(call).__doc__:
        raise KremyDefinitionError(
            f"{name}.__call__ has a docstring, and a PluginCommand's doc is its class's: move it there (its Args: "
            "describe __call__'s parameters)"
            )
    if (owner := next((klass for klass in cls.__mro__ if "__post_init__" in vars(klass)), None)) is not None:
        #* It runs as the object is made, before __call__ is given its inputs: the one place that sees them is __call__.
        where = name if owner is cls else f"{name}'s {owner.__name__}"
        raise KremyDefinitionError(
            f"{where}.__post_init__ runs before __call__ is given its inputs, and a PluginCommand is run by its "
            "__call__ alone: move it to the top of __call__"
            )
    if is_hidden(call):
        raise KremyDefinitionError(
            f"{name}.__call__ is marked @hide, and a PluginCommand is hidden as a whole: put @hide on class {name}"
            )
    return call


def _name_keyword_as_text(cls: type, given: object) -> str | None:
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


def class_command_name(cls: GroupClass | PluginClass) -> str:
    """
    A group's or a plugin's name: its `name = ...`, else its class name in lower case (`DeployAll` is
    `deployall`), read by the flags' rules (`command_key`).

    Raises:
        KremyDefinitionError: A name that isn't text, or isn't one word of letters, digits, `-` and `_`, starting with
            a letter or a digit; a name with `__`.
    """
    given = _name_keyword_as_text(cls, class_name_keyword(cls))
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


def take_command_name(holder: type, owners: dict[str, str], name: str, what: str) -> None:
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
