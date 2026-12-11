"""
A class's members, by the rules of its kind (app, group): its public methods are its commands, its private
ones' names are kept, and anything else public that is no flag is refused, with the fix.
"""
from .._classes import BaseApp, CommandGroup, KremyBase
from .._spec import KremyDefinitionError, hidden_flag_names, is_hidden
from collections.abc import Callable
from dataclasses import Field
from types import FunctionType
from typing import Final, Literal
import inspect
import re
import sys


__all__ = [
    "check_shadowed_builtins",
    "ClassKind",
    "collect_cls_members",
    ]


#* What a class is to the rules of its members.
type ClassKind = Literal["app", "group"]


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
_KREMY_BASES: Final = frozenset({*KremyBase.__mro__, BaseApp, CommandGroup})


def collect_cls_members(cls: type, kind: ClassKind) -> tuple[list[tuple[str, FunctionType]], frozenset[str]]:
    """
    A class's public methods (its commands, in the order declared, its bases' first) and its private methods'
    names, every other member checked against the rules of its kind.

    Raises:
        KremyDefinitionError: `kremy` used as a name; `__call__` on an app or a group; a public staticmethod,
            classmethod or property; an app or a group inside a class; a public class attribute without an annotation;
            a name with `__`.
    """
    members: dict[str, object] = {}
    for klass in reversed(cls.__mro__):
        if klass not in _KREMY_BASES and klass is not object:
            members.update(vars(klass))

    annotated = set(getattr(cls, "__dataclass_fields__", {}))      # flags, and ClassVar names
    label = cls.__name__
    methods: list[tuple[str, FunctionType]] = []
    private: set[str] = set()
    for name, value in members.items():
        if name == "kremy":
            raise KremyDefinitionError(f"{label}.kremy: kremy is the library's (self.kremy.root is the app); rename it")
        if name == "__call__":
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
                if isinstance(value, FunctionType) and (is_hidden(value) or hidden_flag_names(value)):
                    raise KremyDefinitionError(
                        f"{label}.{name} is private (it starts with _), so it is not on the command line, and hiding "
                        "it says nothing: remove @hide or @hide_flags"
                        )
            continue
        if "__" in name:
            raise KremyDefinitionError(f"{label}.{name} has a double underscore. Use one: {re.sub(r'_{2,}', '_', name)}")
        if isinstance(value, FunctionType):
            methods.append((name, value))
            continue
        _refuse_member(cls, name, value, kind = kind)

    _check_context_pairs(label, members)

    return methods, frozenset(private)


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
        KremyDefinitionError: A staticmethod, classmethod or property; an app or a group inside a class; a flag of a
            mixin that isn't a dataclass; an attribute with no annotation.
    """
    label = cls.__name__
    match value:
        case staticmethod() | classmethod():
            decorator = "staticmethod" if isinstance(value, staticmethod) else "classmethod"
            raise KremyDefinitionError(
                f"{label}.{name} is a {decorator}, and a command takes self first: def {name}(self, ...). Or make "
                f"it private (_{name})"
                )
        case property():
            raise KremyDefinitionError(
                f"{label}.{name} is a property, which the command line can neither run nor type. Make it private "
                f"(_{name}), or a method"
                )
        case type():
            #* A class inside a class is never read as part of the tree: it is defined beside it and listed, so the
            #* tree is said in one way (Main's list, a group's commands = [...]).
            if issubclass(value, BaseApp):
                raise KremyDefinitionError(
                    f"{label}.{name} is an app inside {label}, and an app is never inside another class: define it "
                    f"beside {label}, and run it with Main({name})"
                    )
            if issubclass(value, CommandGroup):
                location_record = "Main's list" if kind == "app" else f"{label}'s commands = [...]"
                raise KremyDefinitionError(
                    f"{label}.{name} is a class inside {label}: define it beside {label}, and list it in {location_record}"
                    )
        case Field():
            #* A flag() declared in a mixin that is no dataclass: dataclasses take fields only from dataclass
            #* bases, so it never became one of this class's flags.
            owner = next(klass for klass in cls.__mro__ if name in vars(klass))
            refusal = KremyDefinitionError(
                f"{label}.{name} is a flag of {owner.__name__}, a mixin that isn't a dataclass, so {label} can't "
                f"take its flags. Write @flags above class {owner.__name__}"
                )
            refusal.about = owner                   # its line: where the fix goes
            raise refusal
        case _:
            raise KremyDefinitionError(
                f"{label}.{name} has no annotation, and a flag must say its type: "
                f"{name}: {type(value).__name__} = {value!r} (or _{name}, if it is no flag)"
                )
