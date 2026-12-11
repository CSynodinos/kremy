"""
What holds across the app's classes: a group's or command class's generic agrees with where it is placed (its root the
app, or a `Protocol` the app fits; its parent the group above), and every name typed after a command means one thing
along its path.
"""
from .nodes import CommandClass, GroupClass
from .._classes import CommandGroup, declared_generic, is_command_class
from .._spec import CommandSpec, Flag, KremyDefinitionError, forms_of, function_label
from typing import Any, ForwardRef, Protocol
import inspect
import sys


__all__ = [
    "check_command_placement",
    "check_unique_along_path",
    ]


def check_command_placement(cls: GroupClass | CommandClass, app: type, parent: type | None, *, plugin: bool = False) -> None:
    """
    A group's or command class's generic, against where it is placed: the root it names is the app (a class the app
    is or derives from, or a `Protocol` whose members the app has, read with `get_protocol_members`: no
    `@runtime_checkable` needed), and the parent it names the group it is in (`None`, the default, is directly under
    the app; `Any` says nothing of it: directly under the app or in any group). A name written as text (`CommandGroup["App"]`) is resolved where the class is defined. A class with no
    generic says nothing, and is placed where it is listed.

    Args:
        cls (GroupClass | CommandClass): The class.
        app (type): The app.
        parent (type | None): The group whose `commands = [...]` lists it, or `None` for `Main`'s list.
        plugin (bool): It is a plugin, which goes directly under the app.

    Raises:
        KremyDefinitionError: A name that can't be resolved, a root that isn't the app (or a `Protocol` it lacks
            members of), a parent that isn't where the class is placed.
    """
    generic = declared_generic(cls)
    if generic is None:
        return
    root, named_parent = (_resolved(cls, written) for written in generic)
    kind = "CommandGroup" if issubclass(cls, CommandGroup) else "Command"
    where = f", {parent.__name__}" if parent is not None else ""
    fix = f"class {cls.__name__}({kind}[{app.__name__}{where}])"
    if root is not None:
        _check_root(cls, root, app, fix)
    if named_parent is Any:
        return                                          # some group, or the app: not said, so nothing to check
    if named_parent is None and parent is not None:
        raise KremyDefinitionError(
            f"{cls.__name__} is in {parent.__name__}'s commands, and its generic puts it directly under the app: {fix}"
            )
    if named_parent is None or (parent is not None and _fits(parent, named_parent)):
        return
    name = cls.__name__
    if not isinstance(named_parent, type):
        raise KremyDefinitionError(f"{name}'s generic names {named_parent!r} as its parent, which is no class: {fix}")
    named = named_parent.__name__
    if not _is_protocol(named_parent) and issubclass(app, named_parent):
        raise KremyDefinitionError(
            f"{name}'s generic names the app, {named}, as its parent, and a class directly under the app names "
            f"none: {fix}"
            )
    if not _is_protocol(named_parent) and is_command_class(named_parent):
        raise KremyDefinitionError(
            f"{name}'s generic names {named} as its parent, and {named} is a Command, which holds no other: {fix}"
            )
    if plugin:
        raise KremyDefinitionError(
            f"{name}'s generic puts it under {named}, and a plugin goes directly under the app: {fix}"
            )
    if parent is not None and _is_protocol(named_parent):
        missing = _missing_members(named_parent, parent)
        needs = missing[0] if len(missing) == 1 else f"{', '.join(missing[:-1])} and {missing[-1]}"
        them = "it" if len(missing) == 1 else "them"
        raise KremyDefinitionError(
            f"{name}'s generic names {named} as its parent, which needs {needs}: {parent.__name__}, the group it is "
            f"in, doesn't have {them}"
            )
    if parent is None and _is_protocol(named_parent):
        raise KremyDefinitionError(
            f"{name}'s generic puts it under a group that fits {named}, and it is in Main's list, directly under the "
            f"app: list it in that group's commands = [...], or write {fix}"
            )
    if parent is None:
        raise KremyDefinitionError(
            f"{cls.__name__}'s generic puts it under {named_parent.__name__}, and it is in Main's list, directly under "
            f"the app. List it in {named_parent.__name__}'s commands = [...], or write {fix}"
            )
    raise KremyDefinitionError(
        f"{cls.__name__}'s generic puts it under {named_parent.__name__}, and it is in {parent.__name__}'s commands: "
        f"{fix}"
        )


def _resolved(cls: type, written: object) -> object:
    """
    A name of a generic as a class: written as text, read where the class is defined.

    Raises:
        KremyDefinitionError: A name that can't be found there.
    """
    if not isinstance(written, (str, ForwardRef)):
        return written
    text = written if isinstance(written, str) else written.__forward_arg__
    try:
        module = sys.modules.get(cls.__module__)
        return eval(text, vars(module) if module is not None else {})       # a name, as get_type_hints reads one
    except Exception:                                   # NameError, or an expression that fails to be read
        raise KremyDefinitionError(
            f"{cls.__name__}'s generic names {text}, which can't be found where {cls.__name__} is defined. Import it "
            "there"
            ) from None


def _fits(placed: type, named: object) -> bool:
    """Whether a class is what a generic names: that class or a subclass, or a `Protocol` whose members it has."""
    if not isinstance(named, type):
        return False
    if _is_protocol(named):
        return not _missing_members(named, placed)
    return issubclass(placed, named)


def _missing_members(protocol: type, cls: type) -> list[str]:
    """The members of a `Protocol` a class lacks, sorted."""
    have = set(dir(cls)) | set(getattr(cls, "__dataclass_fields__", {}))
    return sorted(member for member in _protocol_members(protocol) if member not in have)


def _check_root(cls: type, root: object, app: type, fix: str) -> None:
    """
    The root a generic names, against the app.

    Raises:
        KremyDefinitionError: Not a class; a class the app isn't; a `Protocol` whose members the app lacks.
    """
    if isinstance(root, type) and _is_protocol(root):
        missing = _missing_members(root, app)
        if missing:
            needs = missing[0] if len(missing) == 1 else f"{', '.join(missing[:-1])} and {missing[-1]}"
            them = "it" if len(missing) == 1 else "them"
            raise KremyDefinitionError(
                f"{cls.__name__}'s generic names {root.__name__} as its app, which needs {needs}: {app.__name__} "
                f"doesn't have {them}"
                )
        return
    if not isinstance(root, type):
        raise KremyDefinitionError(f"{cls.__name__}'s generic names {root!r} as its app, which is no class: {fix}")
    if not issubclass(app, root):
        raise KremyDefinitionError(
            f"{cls.__name__}'s generic names {root.__name__} as its app, and the app is {app.__name__}: {fix}"
            )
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
