"""
A class's members, by the rules of its kind (app, group, plugin command): its public methods are its commands (a plugin
command's is its `__call__`), its private ones' names are kept, and anything else public that is no flag is refused, with
the fix.
"""
from .flag_fields import field_default
from .._classes import BaseApp, CommandGroup, KremyBase, PluginCommand, PluginGroup
from .._spec import REQUIRED, KremyDefinitionError, annotation_name, hidden_flag_names, is_hidden
from collections.abc import Callable
from dataclasses import Field, fields
from types import FunctionType
from typing import Any, Final, Literal, cast, get_type_hints
import inspect
import re
import sys


__all__ = [
    "check_shadowed_builtins",
    "ClassKind",
    "collect_cls_members",
    "Method",
    "refuse_command_attributes",
    ]


#* What a class is to the rules of its members.
type ClassKind = Literal["app", "group", "command"]


def check_shadowed_builtins(cls: type) -> None:
    """
    Refuse a class whose public member is named like a builtin its annotations use: in the class's body the name is
    the member (`def list(self) -> list[str]`: `list[str]` subscripts the method), and Python's `TypeError` says
    nothing of why. Read only for a class that has such a member; another `TypeError` is left as it is. (Before 3.14
    Python raises it itself, when the class is made.)

    Refusal Examples:
    ```python
    class Example1:
        list: list[str]  # Error: named like Python's builtin `list`

    class Example2:
        dict: dict[str, int]  # Error: named like Python's builtin `dict`
    ```

    Raises:
        KremyDefinitionError: Naming the member, with the fix: a trailing `_`, which kremy leaves out of the name typed.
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
        except NameError:
            continue                                    # a name not found: refused by its command's spec
        except TypeError:
            name = _shadowing_in(owner, shadowing)
            if name is None:
                raise
            raise KremyDefinitionError(
                f"{cls.__name__}.{name} is named like Python's {name}, so in {cls.__name__}'s body {name} is this "
                f"member, and an annotation such as {name}[str] can't use the builtin. Name it {name}_: it is still "
                f"typed {name}"
                ) from None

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
            a class; a public class attribute without an annotation; a name with `__`.
    """
    members: dict[str, object] = {}
    for klass in reversed(cls.__mro__):
        if klass not in _KREMY_BASES and klass is not object:
            members.update(vars(klass))

    annotated = set(getattr(cls, "__dataclass_fields__", {}))      # flags, and ClassVar names
    label = cls.__name__
    methods: list[Method] = []
    private: set[str] = set()
    for name, value in members.items():
        if name == "kremy":
            raise KremyDefinitionError(f"{label}.kremy: kremy is the library's (self.kremy.root is the app); rename it")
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
            #* A flag() declared in a mixin that is no dataclass: dataclasses take fields only from dataclass
            #* bases, so it never became one of this class's flags.
            owner = next(klass for klass in cls.__mro__ if name in vars(klass))
            if kind == "command":
                refusal = _attribute_on_command(
                    cls = cls,
                    name = name,
                    owner = owner,
                    annotation = inspect.get_annotations(owner).get(name),
                    default = field_default(cast("Field[object]", value)),
                    )
                refusal.about = owner
                raise refusal
            refusal = KremyDefinitionError(
                f"{label}.{name} is a flag of {owner.__name__}, a mixin that isn't a dataclass, so {label} can't "
                f"take its flags. Write @flags above class {owner.__name__}"
                )
            refusal.about = owner                   # its line: where the fix goes
            raise refusal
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
                f"{name}: {type(value).__name__} = {value!r} (or _{name}, if it is no flag)"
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
    parameters, so the fix is the parameter it becomes there.
    """
    typed = f": {annotation_name(annotation)}" if annotation is not None else ""
    given = "" if default is REQUIRED else f" = {default!r}"
    parameter = f"def __call__(self, ..., *, {name}{typed}{given})"
    if owner is cls:
        return KremyDefinitionError(
            f"{cls.__name__}.{name} is an attribute, and a PluginCommand takes its inputs in __call__: {parameter}. Or "
            f"make it private (_{name})"
            )
    return KremyDefinitionError(
        f"{cls.__name__}.{name} is a flag of {owner.__name__}, and a PluginCommand takes no flags as attributes: its "
        f"inputs are __call__'s parameters ({parameter}). Or make {cls.__name__} a PluginGroup, which takes them"
        )


def refuse_command_attributes(cls: type) -> None:
    """
    Refuse a public annotated attribute on a plugin command, its own or a mixin's: its inputs are `__call__`'s, so no
    inherited field can change what a word on the command line means.

    Raises:
        KremyDefinitionError: The first one, about its class (a mixin's line, for a mixin's).
    """
    hints = _hints_or_none(cls)
    for found in fields(cls):
        if found.name.startswith("_"):
            continue
        owner = next(
            (klass for klass in cls.__mro__ if found.name in inspect.get_annotations(klass)),
            cls,
            )
        refusal = _attribute_on_command(
            cls = cls,
            name = found.name,
            owner = owner,
            annotation = hints.get(found.name),
            default = field_default(found),
            )
        refusal.about = owner
        raise refusal
    return


def _hints_or_none(cls: type) -> dict[str, Any]:
    """A class's annotations, resolved; none when one can't be (the class's own checks say so after)."""
    try:
        return get_type_hints(cls, include_extras = True)
    except NameError:
        return {}
