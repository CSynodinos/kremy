"""
What holds across the app's classes: a group's or command class's parent is the app (or a `Protocol` the app
fits), and every name typed after a command means one thing along its path.
"""
from .nodes import CommandClass, GroupClass
from .._classes import CommandGroup, declared_parent
from .._spec import CommandSpec, Flag, KremyDefinitionError, forms_of, function_label
from typing import ForwardRef, Protocol, TypeVar
import inspect
import sys


__all__ = [
    "check_parent",
    "check_unique_along_path",
    ]


def check_parent(cls: GroupClass | CommandClass, app: type) -> None:
    """
    A group's or command class's parent, from its generic, against the app: a class the app is (or derives from), or
    a `Protocol` whose members the app has (read with `get_protocol_members`: no `@runtime_checkable` needed). A name written as text (`CommandGroup["App"]`) is
    resolved where the class is defined.

    Raises:
        KremyDefinitionError: No parent named; one that can't be resolved; a class the app isn't; a `Protocol` whose
            members the app lacks.
    """
    kind = "CommandGroup" if issubclass(cls, CommandGroup) else "Command"
    fix = f"class {cls.__name__}({kind}[{app.__name__}])"
    declared = declared_parent(cls)
    if declared is None or isinstance(declared, TypeVar):
        raise KremyDefinitionError(f"{cls.__name__} names no parent: {fix}")
    parent: object = declared
    if isinstance(declared, (str, ForwardRef)):
        text = declared if isinstance(declared, str) else declared.__forward_arg__
        try:
            module = sys.modules.get(cls.__module__)
            parent = eval(text, vars(module) if module is not None else {})  # a name, as get_type_hints reads one
        except NameError:
            raise KremyDefinitionError(
                f"{cls.__name__}'s parent {text} can't be found where {cls.__name__} is defined. Import it there"
                ) from None
    if isinstance(parent, type) and _is_protocol(parent):
        name = parent.__name__
        have = set(dir(app)) | set(getattr(app, "__dataclass_fields__", {}))
        missing = sorted(member for member in _protocol_members(parent) if member not in have)
        if missing:
            needs = missing[0] if len(missing) == 1 else f"{', '.join(missing[:-1])} and {missing[-1]}"
            raise KremyDefinitionError(f"{cls.__name__}'s parent {name} needs {needs}, which {app.__name__} doesn't have")
        return
    if not isinstance(parent, type):
        raise KremyDefinitionError(f"{cls.__name__}'s parent {parent!r} is no class: {fix}")
    if not issubclass(app, parent):
        raise KremyDefinitionError(f"{cls.__name__}'s parent is {parent.__name__}, and the app is {app.__name__}: {fix}")
    return


def _is_protocol(cls: type) -> bool:
    """
    Whether a class is a `Protocol` (`typing.Protocol` itself is not one: it names no member): `typing.is_protocol`
    (3.13), else what it reads (`_is_protocol`, 3.12).
    """
    if sys.version_info >= (3, 13):
        from typing import is_protocol

        return is_protocol(cls)
    return cls is not Protocol and bool(getattr(cls, "_is_protocol", False))


def _protocol_members(protocol: type) -> frozenset[str]:
    """A `Protocol`'s members: `typing.get_protocol_members` (3.13), else what it reads (`__protocol_attrs__`, 3.12)."""
    if sys.version_info >= (3, 13):
        from typing import get_protocol_members

        return get_protocol_members(protocol)
    return frozenset(getattr(protocol, "__protocol_attrs__", ()))


def _by(owners: list[str]) -> str:
    """Owners as a message lists them: `A and by B`, `A, by B and by C`."""
    if len(owners) == 2:
        return f"{owners[0]} and by {owners[1]}"
    return f"{owners[0]}, " + ", ".join(f"by {owner}" for owner in owners[1:-1]) + f" and by {owners[-1]}"


def check_unique_along_path(spec: CommandSpec, *, plugin_labels: dict[type, str]) -> None:
    """
    Every name typed after a command means one thing: the app's flags, the group's, the command's own flags and its
    positionals typed by name, compared in their typed form.

    Args:
        spec (CommandSpec): The command, its path's flags in it.
        plugin_labels (dict[type, str]): How a plugin's class is named (`plugin "cache" (mycli_cache)`).

    Raises:
        KremyDefinitionError: The first clash, naming both owners, the outer first (`--verbose is declared by App and
            by Deploy`).
    """
    def owner_of(flag: Flag) -> str:
        if flag.of_class is not None and flag.of_class in plugin_labels:
            return plugin_labels[flag.of_class]
        return flag.owner

    own_label = function_label(inspect.unwrap(spec.target))
    entries: list[tuple[str, str]] = [
        *((typed, owner_of(flag)) for layer in spec.layers for flag in layer.flags for typed in forms_of(flag)),
        *((typed, flag.owner) for flag in spec.flags if flag.of_class is None for typed in forms_of(flag)),
        *((typed, own_label) for positional in spec.positionals for typed in forms_of(positional)),
        ]

    #* Each entry is one flag or positional, and a class's own two of one form are refused before: any form seen twice
    #* is a clash, whatever the owners are called (two classes may share a name).
    declared: dict[str, list[str]] = {}
    for form, owner in entries:
        declared.setdefault(form, []).append(owner)
    clashes = [(form, owners) for form, owners in declared.items() if len(owners) > 1]
    if clashes:
        said = [f"{form} is declared by {_by(owners)}" for form, owners in clashes]
        pair = len(clashes) == 1 and len(clashes[0][1]) == 2
        fix = "Rename one of them" if pair else "Rename them, so each form is typed once"
        raise KremyDefinitionError(f"{'; '.join(said)}. {fix}")

    return
