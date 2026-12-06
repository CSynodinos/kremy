"""
The building blocks of a class app: `flag()`, `BaseApp`, `CommandGroup[ParentT]` and `Command[ParentT]`.

A class derived from one of them is a standard dataclass (its annotated attributes are its flags, all keyword-only),
on an `enforced.Enforced` base, so that what Python hands it (built directly, assigned in a command, a helper method
called) is checked as well (`PLAN_classes.md`, question 1). The command line is not read here: `Main` describes the
classes (`_app.py`), and kremy's binder checks what was typed, every layer at once. `Enforced`'s options are fixed
once on kremy's base and are not kremy's API: a class keyword of enforced's on an app is refused.

At run time kremy hands each object it makes one thing, under the one name it reserves: `self.kremy`, whose `parent`
is the app for a group or a command class (question 2).
"""
from ._spec import KremyDefinitionError
from collections.abc import Callable
from dataclasses import MISSING, dataclass, field
from typing import Any, Final, Never, dataclass_transform, overload
from enforced import Enforced


__all__ = [
    "BaseApp",
    "Command",
    "CommandGroup",
    "KremyContext",
    "flag",
    ]


#* Where a flag's doc is kept in its field's metadata.
FLAG_DOC: Final = "kremy.doc"
#* Where kremy keeps an object's run-time state (`self.kremy`), and a class's `name = ...`: dunder names, never a flag.
_CONTEXT: Final = "__kremy_context__"
_NAME: Final = "__kremy_name__"
_DOC: Final = "__kremy_doc__"
_PLUGINS: Final = "__kremy_plugins__"


@overload
def flag[T](*, default: T, doc: str = "") -> T: ...
@overload
def flag[T](*, default_factory: Callable[[], T], doc: str = "") -> T: ...
@overload
def flag(*, doc: str = "") -> Any: ...
def flag(*, default: Any = MISSING, default_factory: Any = MISSING, doc: str = "") -> Any:
    """
    A flag that is an attribute of an app, a group or a command class, with its doc: a real `dataclasses.Field`
    (keyword-only), its doc in its metadata, so the dataclass is built unchanged. Every argument is given by keyword
    (the owner, 2026-12-06: explicit, and `dataclass_transform` reads a default only by the name `default`, so an
    editor knows which flags have one; `flag(False)` read as no default to pyright).

    Without a default it is required (by every command under it). A `bool` flag is a switch: its default is `False`.

        >>> class App(BaseApp):
        ...     verbose: bool = flag(default = False, doc = "Print every step.")
        ...     tags: list[str] = flag(default_factory = list, doc = "Repeat to add several.")
        ...     token: str = flag(doc = "Required: there is no default.")

    Args:
        default (Any): Its default; none means required.
        default_factory (Callable[[], Any]): Makes its default, once per object (a list's, a set's).
        doc (str): What the help shows for it.

    Returns:
        Any: The field (typed as the default, for an editor).

    Raises:
        KremyDefinitionError: Both a default and a default_factory.
    """
    if default is not MISSING and default_factory is not MISSING:
        raise KremyDefinitionError("flag() takes a default or a default_factory, not both. Give one of them")
    return field(default = default, default_factory = default_factory, kw_only = True, metadata = {FLAG_DOC: doc})


class KremyContext[ParentT]:
    """
    What kremy hands an object of a group or a command class at run time, as `self.kremy` (the one name kremy
    reserves: an app may want `parent` for its own API; the owner, 2026-12-06).

    Args:
        parent (ParentT): The app the group or command class is under, typed by its generic (`CommandGroup[App]`).
    """
    __slots__ = ("_parent",)

    def __init__(self, parent: ParentT, /) -> None:
        self._parent: ParentT = parent
        return

    @property
    def parent(self) -> ParentT:
        """The app this group or command class is under: `self.kremy.parent.verbose`."""
        return self._parent


class KremyAppContext:
    """What kremy hands the app's object at run time, as `self.kremy`: nothing yet (the app has no parent)."""
    __slots__ = ()


@dataclass_transform(kw_only_default = True, field_specifiers = (flag,))
class _KremyBase(Enforced, deep = True):
    """
    kremy's base of the three: the class made a dataclass (keyword-only), `Enforced`'s options fixed here once (a
    subclass naming none inherits them), and the class keywords kremy takes read before anything of enforced's could
    be passed on (none is).
    """
    __slots__ = ()

    def __init_subclass__(cls, **keywords: Any) -> None:
        super().__init_subclass__()                     # nothing of enforced's passed on: its options aren't kremy's API
        if cls.__module__ != __name__:                  # an app's class; kremy's own bases stay plain
            #* Its own docstring, kept before dataclass writes one of its own (`Deploy(region: str = 'eu')`).
            type.__setattr__(cls, _DOC, vars(cls).get("__doc__"))
            dataclass(kw_only = True)(cls)
        return


def _refuse_keywords(cls: type, kind: str, keywords: dict[str, Any], takes: str, /) -> None:
    """
    Refuse class keywords a kind doesn't take, `Enforced`'s among them, with what it takes instead.

    Args:
        cls (type): The class being made.
        kind (str): `BaseApp`, `CommandGroup` or `Command`.
        keywords (dict[str, Any]): The keywords left over.
        takes (str): What the kind takes, for the message.

    Raises:
        KremyDefinitionError: For the first one.
    """
    if keywords:
        raise KremyDefinitionError(f"{cls.__name__}: {next(iter(keywords))} is not a class keyword of {kind}; {takes}")
    return


class BaseApp(_KremyBase):
    """
    The app of a class app: its annotated attributes are the global flags (typed after the command, or before the
    path), its public methods the top-level commands. `Main(App, [Deploy, Status, Build])` puts it together.

        >>> class App(BaseApp):
        ...     verbose: bool = flag(default = False, doc = "Print every step.")
        ...
        ...     def check(self) -> None:
        ...         \"\"\"Check that the settings can be read.\"\"\"

    Its one class keyword names its plugins (`PLAN_classes.md`, question 4): `class App(BaseApp, plugins = "mycli")`
    reads the entry points of the group `mycli.plugins`; without it, none are read. Its name is how it was started.
    """
    __slots__ = ()

    def __init_subclass__(cls, *, plugins: str | None = None, **keywords: Never) -> None:
        _refuse_keywords(cls, "BaseApp", keywords, "it takes plugins = ...")
        super().__init_subclass__()
        if plugins is not None:
            type.__setattr__(cls, _PLUGINS, plugins)    # a class derived from the app inherits it
        return

    @property
    def kremy(self) -> KremyAppContext:
        """kremy's run-time state for the app: nothing yet."""
        return KremyAppContext()


class _BaseCommandContainer[ParentT](_KremyBase):
    """What a group and a command class share: a name (`name = ...`, else the class's in lower case) and a parent."""
    __slots__ = ()

    def __init_subclass__(cls, *, name: str | None = None, **keywords: Never) -> None:
        if cls.__module__ != __name__:
            kind = next(base.__name__ for base in cls.__mro__ if base in (CommandGroup, Command))
            _refuse_keywords(cls, kind, keywords, "it takes name = ...")
        super().__init_subclass__()
        type.__setattr__(cls, _NAME, name)
        return

    @property
    def kremy(self) -> KremyContext[ParentT]:
        """kremy's run-time state: `self.kremy.parent` is the app."""
        context = vars(self).get(_CONTEXT)
        if context is None:
            raise AttributeError(
                f"{type(self).__name__}.kremy is set by kremy when a command runs, and this "
                f"{type(self).__name__} was made outside one"
                )
        return context


class CommandGroup[ParentT](_BaseCommandContainer[ParentT]):
    """
    A group of commands under the app (`mycli deploy run`): its annotated attributes are its flags (typed after the
    command), its public methods its commands. Its parent is the app, typed by the generic:
    `class Deploy(CommandGroup[App])` gives `self.kremy.parent: App`. Named after the class in lower case, or
    `name = ...` as a class keyword. A group has no `__call__`: nothing is both runnable and a group.
    """
    __slots__ = ()


class Command[ParentT](_BaseCommandContainer[ParentT]):
    """
    One command under the app, run by its `__call__` (`mycli build out --fast`): its annotated attributes are its
    flags, `__call__`'s parameters its positionals only, and it has no public method. Its parent is the app, typed by
    the generic: `class Build(Command[App])`. Named after the class in lower case, or `name = ...`.
    """
    __slots__ = ()


def class_name_keyword(cls: type, /) -> str | None:
    """The `name = ...` a group or command class gave itself, `None` when it gave none (a subclass inherits none)."""
    return vars(cls).get(_NAME)


def plugins_keyword(cls: type, /) -> object:
    """The `plugins = ...` an app gave itself or its base app, as given (`Main` checks it); `None` when none did."""
    return getattr(cls, _PLUGINS, None)


def own_doc(cls: type, /) -> str:
    """A class's own docstring, cleaned, or empty: never its base's, nor the one dataclass writes."""
    import inspect
    return inspect.cleandoc(vars(cls).get(_DOC) or "")


def attach(instance: object, parent: object | None, /) -> None:
    """
    Give an object kremy made its run-time state: `self.kremy`, its `parent` the app (none for the app itself).

    Args:
        instance (object): The app, the group or the command class's object.
        parent (object | None): The app, for a group or a command class.
    """
    if parent is not None:
        object.__setattr__(instance, _CONTEXT, KremyContext(parent))
    return


def declared_parent(cls: type, /) -> object | None:
    """
    The parent a group or command class names in its generic, as written: `App` for `CommandGroup[App]`, the text
    `"App"` (or a `ForwardRef`) for `CommandGroup["App"]`, resolved by `Main` when it builds, not here (a class is
    made before its app may exist: no import cycle). `None` when it names none (`CommandGroup` bare).

    Args:
        cls (type): A subclass of `CommandGroup` or `Command`.
    """
    from types import get_original_bases
    from typing import get_args, get_origin

    for klass in cls.__mro__:
        for base in get_original_bases(klass) if isinstance(klass, type) else ():
            if get_origin(base) in (CommandGroup, Command) and get_args(base):
                return get_args(base)[0]
    return None
