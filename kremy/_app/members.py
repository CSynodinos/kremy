"""
A class's members, by the rules of its kind (app, group, plugin command): its public methods are its commands (a plugin
command's is its `__call__`), its private ones' names are kept, and anything else public that is no flag is refused, with
the fix.
"""
from .flag_fields import RESERVED_NAME, field_default
from .._classes import BaseApp, CommandGroup, KremyBase, PluginCommand, PluginGroup
from .._spec import REQUIRED, KremyDefinitionError, annotation_name, joined_with_and
from .._spec.hiding import hidden_flag_names, is_hidden
from .._spec.names import value_as_code
from collections.abc import Callable, Iterator
from dataclasses import Field, fields
from types import FunctionType
from typing import Any, ClassVar, Final, Literal, cast, get_origin, get_type_hints
import inspect
import re
import sys


__all__ = [
    "check_class_can_be_made",
    "check_shadowed_builtins",
    "ClassKind",
    "collect_cls_members",
    "Method",
    "refuse_command_attributes",
    ]


#* What a class is to the rules of its members.
type ClassKind = Literal["app", "group", "command"]


def check_class_can_be_made(cls: type) -> None:
    """
    Refuse a class kremy could never make an object of, which would fail only when one of its commands runs.

    Raises:
        KremyDefinitionError: A method left abstract; no `__dict__` to keep `self.kremy` in; a base that kept kremy from
            reading it.
    """
    label = cls.__name__
    abstract: list[str] = sorted(getattr(cls, "__abstractmethods__", ()))
    if abstract:
        if abstract[0] in getattr(cls, "__dataclass_fields__", {}):
            raise KremyDefinitionError(
                f"{label}.{abstract[0]} is abstract in one of its bases, and a flag stands for it only with a default: "
                f"{abstract[0]}: ... = <default>"
                )
        raise KremyDefinitionError(
            f"{label} leaves {joined_with_and(abstract)} abstract, so no {label} can be made. "
            f"Write def {abstract[0]}(self, ...) in {label}"
            )
    if cls.__dictoffset__ == 0:
        raise KremyDefinitionError(
            f"{label} has __slots__, which leave no room for what kremy keeps on it (self.kremy). Remove __slots__"
            )
    if "__dataclass_fields__" not in vars(cls):
        #* Every app's class is made a dataclass by kremy's own __init_subclass__, which a base before it may never call.
        bases = [klass.__name__ for klass in _own_classes(cls) if klass is not cls and "__init_subclass__" in vars(klass)
                 and klass.__module__ != "typing"]
        raise KremyDefinitionError(
            f"{label} was never set up by kremy: the __init_subclass__ of {' or '.join(bases)} doesn't call "
            "super().__init_subclass__(**keywords). Call it there"
            )
    return


def _own_classes(cls: type) -> Iterator[type]:
    """The classes a class is made of that are the app's, itself first: neither kremy's bases nor `object`."""
    return (klass for klass in cls.__mro__ if klass not in _KREMY_BASES and klass is not object)


def _declares_a_protocol(cls: type) -> bool:
    """
    Whether a class is a `Protocol` itself: it says what is needed, and declares nothing. Read on the class alone, not as
    `typing.is_protocol` does: a mixin under a `Protocol` inherits its mark when an `__init_subclass__` of its bases
    doesn't call `super()`.
    """
    return bool(vars(cls).get("_is_protocol", False))


def check_shadowed_builtins(cls: type) -> None:
    """
    Refuse a class whose public member, or a mixin's, is named like a builtin its annotations use: in the class's body
    the name is the member (`def list(self) -> list[str]`: `list[str]` subscripts the method), and Python's
    `TypeError` says nothing of why. (Before 3.14 Python raises it itself, when the class is made.)

    Refusal Examples:
    ```python
    class Example1:
        list: list[str]  # Error: named like Python's builtin `list`

    class Example2:
        dict: dict[str, int]  # Error: named like Python's builtin `dict`
    ```

    Raises:
        KremyDefinitionError: About the class that has the member, with the fix: a trailing `_`, which kremy leaves out
            of the name typed.
    """
    for klass in _own_classes(cls):
        _check_shadowed_in(klass)
    return


def _check_shadowed_in(cls: type) -> None:
    """
    `check_shadowed_builtins` for one class: its annotations are read only when it has such a member, and one that fails
    for another reason is left to what reads it (`resolved_hints`).
    """
    import builtins

    shadowing = [name for name in vars(cls) if not name.startswith("_") and hasattr(builtins, name)]
    if not shadowing:
        return
    owners: list[type | Callable[..., object]] = [cls]
    for member in vars(cls).values():
        function: object = getattr(member, "__func__", member)             # a classmethod's or staticmethod's own
        if inspect.isfunction(function):
            owners.append(function)
    for owner in owners:
        try:
            inspect.get_annotations(owner)
        except TypeError:
            name = _shadowing_in(owner, shadowing)
            if name is None:
                continue
            raise KremyDefinitionError(
                f"{cls.__name__}.{name} is named like Python's {name}, so in {cls.__name__}'s body {name} is this "
                f"member, and an annotation such as {name}[str] can't use the builtin. Name it {name}_: it is still "
                f"typed {name}",
                about = cls,
                ) from None
        except Exception:
            continue                                    # refused by its command's spec, if it is a command's
    return


def _shadowing_in(owner: type | Callable[..., object], shadowing: list[str]) -> str | None:
    """Which of the shadowing names an owner's annotations use, as their text shows; `None` when none is."""
    if sys.version_info < (3, 14):
        return None                                     # before 3.14 the class itself fails, before kremy reads it
    import annotationlib
    try:
        texts = annotationlib.get_annotations(owner, format = annotationlib.Format.STRING).values()
    except (TypeError, NameError):
        return None
    used = " ".join(str(text) for text in texts)
    return next((name for name in shadowing if re.search(rf"\b{name}\b", used)), None)


#* kremy's own bases: their members are never an app's (the `kremy` property among them).
_KREMY_BASES: Final = frozenset({*KremyBase.__mro__, BaseApp, CommandGroup, PluginGroup, PluginCommand})


#* A command of a class: its name, its function, and whether it is a staticmethod's (called without the object).
type Method = tuple[str, FunctionType, bool]


def collect_cls_members(cls: type, kind: ClassKind) -> tuple[list[Method], frozenset[str]]:
    """
    A class's public methods and staticmethods (its commands, in the order declared, its bases' first) and its private
    methods' names, every other member checked against the rules of its kind.

    Raises:
        KremyDefinitionError: `kremy` used as a name; `__call__` on an app or a group, or none on a plugin command; a
            public method on a plugin command; a public classmethod or property; an app or a group inside
            a class; a public class attribute without an annotation; a flag that is a method elsewhere in the class's
            bases; a public annotated attribute of a mixin that isn't a dataclass; a name with `__`.
    """
    members: dict[str, object] = {}
    for klass in reversed(tuple(_own_classes(cls))):
        members.update(vars(klass))

    if "kremy" in members:
        raise KremyDefinitionError(RESERVED_NAME.format(cls.__name__))
    _refuse_flags_as_methods(cls)
    class_vars = _collect_mixin_class_vars(cls, members, kind)
    annotated = {*getattr(cls, "__dataclass_fields__", {}), *class_vars}    # flags, and ClassVar names
    label = cls.__name__
    methods: list[Method] = []
    private: set[str] = set()
    for name, value in members.items():
        if name == "__call__":
            if kind == "command":
                continue
            what = "an app" if kind == "app" else "a group"
            raise KremyDefinitionError(
                f"{label} has __call__, and {what} is never run itself: every command is a method. Name it as "
                "one (def run(self, ...))"
                )
        if name in annotated or (name.startswith("__") and name.endswith("__")):
            continue
        if name.startswith("_"):
            if isinstance(value, (FunctionType, staticmethod, classmethod)):
                private.add(name)
                inner = _function_of(cast(object, value))
                if inner is not None and (is_hidden(inner) or hidden_flag_names(inner)):
                    raise KremyDefinitionError(
                        f"{label}.{name} is private (it starts with _), so it is not on the command line, and hiding "
                        "it says nothing: remove @hide or @hide_flags"
                        )
            continue
        if "__" in name:
            raise KremyDefinitionError(f"{label}.{name} has a double underscore. Use one: {re.sub(r'_{2,}', '_', name)}")
        function = _function_of(value)
        if kind != "command" and function is not None:
            #* A staticmethod is a command too, with no self: called without the object.
            methods.append((name, function, function is not value))
            continue
        _refuse_member(cls, name, value, kind = kind)

    if kind == "command" and "__call__" not in members:
        raise KremyDefinitionError(f"{label} has no __call__, and a PluginCommand is run by it: def __call__(self, ...)")
    _check_context_pairs(label, members)

    return methods, frozenset(private)


def _refuse_flags_as_methods(cls: type) -> None:
    """
    Refuse a name that is a flag in one of the classes `cls` is made of and a method (or a property) in another: one of
    the two would be dropped in silence. A `Protocol`'s is what it needs, not a member; and a property (an abstract one
    most of all) that a flag's default overrides is read as the flag, as the class says.
    """
    flags = {field.name for field in fields(cls)}
    overridden: set[str] = set()                        # what a class before this one has: Python finds that one
    for klass in _own_classes(cls):
        for name, value in vars(klass).items():
            if name in flags and isinstance(value, (FunctionType, staticmethod, classmethod, property)) and (
                not _declares_a_protocol(klass)
                ):
                if isinstance(value, property) and name in overridden:
                    continue
                what = "property" if isinstance(value, property) else "method"
                raise KremyDefinitionError(f"{cls.__name__}.{name} is both a flag and a {what}. Rename one of them")
        overridden.update(vars(klass))
    return


def _collect_mixin_class_vars(cls: type, members: dict[str, object], kind: ClassKind) -> set[str]:
    """
    Refuse a public annotated attribute of a mixin that isn't a dataclass: dataclasses take fields only from dataclass
    bases, so it would be no flag, and nothing would say so. One the class has as its own flag, or as a method, is what
    the mixin needs, and so is a `Protocol`'s.

    Returns:
        set[str]: The names those mixins annotate as `ClassVar`: no flag, and no mistake.

    Raises:
        KremyDefinitionError: The first one, about the mixin.
    """
    class_vars: set[str] = set()
    known = getattr(cls, "__dataclass_fields__", {})
    for klass in _own_classes(cls):
        if "__dataclass_fields__" in vars(klass) or _declares_a_protocol(klass):
            continue
        hints = _hints_or_none(klass)
        for name in inspect.get_annotations(klass):
            annotation = hints.get(name)
            if annotation is ClassVar or get_origin(annotation) is ClassVar:
                class_vars.add(name)
                continue
            if name.startswith("_") or name in known:
                continue
            value = members.get(name, REQUIRED)
            if _function_of(value) is not None or isinstance(value, property):
                continue
            if kind == "command":
                default = field_default(cast("Field[object]", value), klass) if isinstance(value, Field) else value
                raise _attribute_on_command(
                    cls = cls,
                    name = name,
                    owner = klass,
                    annotation = annotation,
                    default = default,
                    )
            #* The mixin may be another package's: what is written in the app's own class is the way out then.
            unless = "" if isinstance(value, Field) else (
                f". If it is no flag, name it _{name}, or write {name}: ClassVar[...] in {cls.__name__}"
                )
            raise KremyDefinitionError(
                f"{cls.__name__}.{name} is a flag of {klass.__name__}, a mixin that isn't a dataclass, so "
                f"{cls.__name__} can't take its flags. Write @flags above class {klass.__name__}{unless}",
                about = klass,                          # its line: where the fix goes
                )
    return class_vars


def _function_of(value: object) -> FunctionType | None:
    """The function a member is: a plain method itself, a staticmethod's own; `None` for anything else."""
    function = getattr(cast(object, value), "__func__", None) if isinstance(value, staticmethod) else value
    return function if isinstance(function, FunctionType) else None


#* A context manager's two halves, each with how the missing one is written.
_CONTEXT_PAIRS: Final = (
    ("__enter__", "__exit__", "def __enter__(self) -> Self", "def __exit__(self, *exc: object) -> None"),
    ("__aenter__", "__aexit__", "async def __aenter__(self) -> Self", "async def __aexit__(self, *exc: object) -> None"),
    )


def _check_context_pairs(label: str, members: dict[str, object]) -> None:
    """
    Refuse half a context manager: kremy enters an object it makes, and leaves it when the command ends.

    Raises:
        KremyDefinitionError: `__enter__` without `__exit__`, or the other way round (and the async pair).
    """
    for enter, leave, enter_written, leave_written in _CONTEXT_PAIRS:
        if (enter in members) != (leave in members):
            has, lacks, written = (enter, leave, leave_written) if enter in members else (leave, enter, enter_written)
            raise KremyDefinitionError(
                f"{label} has {has} but no {lacks}: kremy enters an object it makes, and leaves it when the command "
                f"ends. Write {written}"
                )
    return


def _refuse_member(cls: type, name: str, value: object, *, kind: ClassKind) -> None:
    """
    A public member that is neither a flag nor a command: refused, with the fix; a plain class inside is let be.

    Raises:
        KremyDefinitionError: A public method on a plugin command; a classmethod or property; an app or a
            group inside a class; a flag of a mixin that isn't a dataclass; an attribute with no annotation.
    """
    label = cls.__name__
    match value:
        case FunctionType() | staticmethod():
            raise KremyDefinitionError(
                f"{label}.{name} is a public method, and a PluginCommand is one command, its __call__. Make it private "
                f"(_{name}), or make {label} a PluginGroup"
                )
        case classmethod():
            #* A command runs on the objects kremy made, with their flags: a class method would bypass them.
            raise KremyDefinitionError(
                f"{label}.{name} is a classmethod, and a command runs on the objects kremy makes, with their flags: "
                f"def {name}(self, ...), a staticmethod, or private (_{name})"
                )
        case property():
            raise KremyDefinitionError(
                f"{label}.{name} is a property, which the command line can neither run nor type. Make it private "
                f"(_{name}), or a method"
                )
        case type():
            #* A class inside a class is never read as part of the tree: it is defined beside it and listed, so the
            #* tree is said in one way (the app's or a group's groups = [...]).
            if issubclass(value, BaseApp):
                raise KremyDefinitionError(
                    f"{label}.{name} is an app inside {label}, and an app is never inside another class: define it "
                    f"beside {label}, and run it with Main({name})"
                    )
            if issubclass(value, (CommandGroup, PluginCommand)) and kind == "command":
                raise KremyDefinitionError(
                    f"{label}.{name} is a class inside {label}, and a PluginCommand holds nothing: define it beside "
                    f"{label}, in a package of its own if it is a plugin too"
                    )
            if issubclass(value, CommandGroup):
                raise KremyDefinitionError(
                    f"{label}.{name} is a class inside {label}: define it beside {label}, and list it in {label}'s "
                    "groups = [...]"
                    )
        case Field():
            #* A flag() with no annotation, in a mixin that is no dataclass (a dataclass refuses it itself).
            owner = next(klass for klass in cls.__mro__ if name in vars(klass))
            if kind == "command":
                raise _attribute_on_command(
                    cls = cls,
                    name = name,
                    owner = owner,
                    annotation = None,
                    default = field_default(cast("Field[object]", value), owner),
                    )
            raise KremyDefinitionError(
                f"{owner.__name__}.{name} has no annotation, and a flag must say its type: {name}: ... = flag(...), "
                f"with @flags above class {owner.__name__}",
                about = owner,
                )
        case _ if callable(value) or hasattr(cast(object, type(value)), "__get__"):
            #* What a decorator made of a method (`functools.cache`, `cached_property`), or an object that is called.
            made = f"{label}.{name} is no plain method, but an object of type {type(cast(object, value)).__name__}"
            if kind == "command":
                raise KremyDefinitionError(
                    f"{made}, and a PluginCommand is one command, its __call__. Make it private (_{name})"
                    )
            raise KremyDefinitionError(
                f"{made}, and a command is one: def {name}(self, ...). Make this one private (_{name}), and call it from "
                "there"
                )
        case _:
            if kind == "command":
                raise _attribute_on_command(
                    cls = cls,
                    name = name,
                    owner = cls,
                    annotation = type(value),
                    default = value,
                    )
            raise KremyDefinitionError(
                f"{label}.{name} has no annotation, and a flag must say its type: "
                f"{name}: {type(value).__name__} = {value_as_code(value)} (or _{name}, if it is no flag)"
                )


def _attribute_on_command(
    cls: type,
    name: str,
    owner: type,
    annotation: object,
    default: object,
    ) -> KremyDefinitionError:
    """
    The refusal of a public attribute on a plugin command, its own or a mixin's: its inputs are `__call__`'s
    parameters, so the fix is the parameter it becomes there. It is about the class whose attribute it is.
    """
    typed = f": {annotation_name(annotation)}" if annotation is not None else ""
    given = "" if default is REQUIRED else f" = {value_as_code(default, annotation)}"
    parameter = f"def __call__(self, ..., *, {name}{typed}{given})"
    if owner is cls:
        return KremyDefinitionError(
            f"{cls.__name__}.{name} is an attribute, and a PluginCommand takes its inputs in __call__: {parameter}. Or "
            f"make it private (_{name})",
            about = cls,
            )
    return KremyDefinitionError(
        f"{cls.__name__}.{name} is a flag of {owner.__name__}, and a PluginCommand takes no flags as attributes: its "
        f"inputs are __call__'s parameters ({parameter}). Or make {cls.__name__} a PluginGroup, which takes them",
        about = owner,
        )


def refuse_command_attributes(cls: type) -> None:
    """
    Refuse a public annotated attribute on a plugin command, its own or a mixin's: its inputs are `__call__`'s, so no
    inherited field can change what a word on the command line means.

    Raises:
        KremyDefinitionError: The first one, about its class (a mixin's line, for a mixin's).
    """
    hints = _hints_or_none(cls)
    for field in fields(cls):
        if field.name.startswith("_"):
            continue
        raise _attribute_on_command(
            cls = cls,
            name = field.name,
            owner = next((klass for klass in cls.__mro__ if field.name in inspect.get_annotations(klass)), cls),
            annotation = hints.get(field.name),
            default = field_default(field, cls),
            )
    return


def _hints_or_none(cls: type) -> dict[str, Any]:
    """A class's annotations, resolved; none when one can't be (the class's own checks say so after)."""
    try:
        return get_type_hints(cls, include_extras = True)
    except Exception:
        return {}
